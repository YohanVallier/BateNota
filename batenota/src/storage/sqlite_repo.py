"""Persistência e auditoria operacional em SQLite.

Guarda o resumo de cada lote e as chaves de NF-e já vistas, para o
conciliador não reprocessar a mesma nota. Valores monetários ficam em
TEXT (string de Decimal): SQLite REAL é ponto flutuante e perde centavos.

LGPD: só entram campos operacionais (lote, contadores, chave, CNPJ do
emitente, número, série, valor e carimbos de tempo). Nome, endereço e
outros dados pessoais não são gravados.
"""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Iterable, Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any

from src.config import settings
from src.models.nfe import NotaFiscal
from src.models.resultado import ResumoLote

logger = logging.getLogger("batenota.storage.sqlite")

# SQLite limita variáveis por statement (SQLITE_MAX_VARIABLE_NUMBER).
# 500 fica folgado abaixo do teto usual (999) e evita um IN gigante.
_TAMANHO_BLOCO_CHAVES = 500

_SQL_CRIAR_EXECUCOES = """
CREATE TABLE IF NOT EXISTS execucoes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lote TEXT NOT NULL,
    executado_em TEXT NOT NULL,
    total_itens INTEGER NOT NULL,
    total_conciliadas INTEGER NOT NULL,
    total_divergencia_valor INTEGER NOT NULL,
    total_duplicadas_ou_invalidas INTEGER NOT NULL,
    total_sem_correspondencia INTEGER NOT NULL,
    valor_total_xml TEXT NOT NULL,
    valor_total_financeiro TEXT NOT NULL,
    valor_total_conciliado TEXT NOT NULL
)
"""

_SQL_CRIAR_CHAVES = """
CREATE TABLE IF NOT EXISTS chaves_processadas (
    chave_acesso TEXT PRIMARY KEY,
    numero_nf INTEGER NOT NULL,
    serie INTEGER NOT NULL,
    emitente_cnpj TEXT NOT NULL,
    valor_total TEXT NOT NULL,
    primeiro_lote TEXT NOT NULL,
    execucao_id INTEGER NOT NULL REFERENCES execucoes(id),
    processado_em TEXT NOT NULL
)
"""

_SQL_INDICE_EXECUCAO = """
CREATE INDEX IF NOT EXISTS idx_chaves_processadas_execucao_id
ON chaves_processadas (execucao_id)
"""

_SQL_INDICE_LOTE = """
CREATE INDEX IF NOT EXISTS idx_chaves_processadas_primeiro_lote
ON chaves_processadas (primeiro_lote)
"""


def _texto_decimal(valor: Decimal) -> str:
    """Serializa Decimal sem perder casas. Nunca usar float/REAL."""
    return str(valor)


class SqliteRepository:
    """Histórico local de execuções e chaves de NF-e já processadas.

    Aceita um arquivo `.db` (cria a pasta pai se faltar) ou `":memory:"`
    para testes. No modo memória a conexão fica aberta até `close()`:
    cada `sqlite3.connect(":memory:")` novo nasceria vazio.
    """

    def __init__(self, db_path: Path | str | None = None) -> None:
        if db_path is None:
            destino: Path | str = settings.sqlite_db_path
        else:
            destino = db_path

        self._em_memoria = str(destino) == ":memory:"
        self._db_path: Path | str = destino
        self._conn: sqlite3.Connection | None = None

        try:
            self._conectar()
            self.inicializar_banco()
        except Exception:
            self.close()
            raise

    def _conectar(self) -> None:
        """Abre a conexão e liga integridade referencial."""
        if self._em_memoria:
            alvo = ":memory:"
        else:
            caminho = Path(self._db_path)
            caminho.parent.mkdir(parents=True, exist_ok=True)
            alvo = str(caminho)

        conexao: sqlite3.Connection | None = None
        try:
            conexao = sqlite3.connect(alvo)
            conexao.row_factory = sqlite3.Row
            conexao.execute("PRAGMA foreign_keys = ON;")
        except sqlite3.Error:
            if conexao is not None:
                conexao.close()
            logger.exception("Falha ao abrir o banco SQLite em %s.", alvo)
            raise

        self._conn = conexao

    def _exigir_conexao(self) -> sqlite3.Connection:
        if self._conn is None:
            raise RuntimeError("Conexão SQLite já encerrada.")
        return self._conn

    def inicializar_banco(self) -> None:
        """Cria tabelas e índices se ainda não existirem."""
        conn = self._exigir_conexao()
        try:
            conn.execute(_SQL_CRIAR_EXECUCOES)
            conn.execute(_SQL_CRIAR_CHAVES)
            conn.execute(_SQL_INDICE_EXECUCAO)
            conn.execute(_SQL_INDICE_LOTE)
            conn.commit()
        except sqlite3.Error:
            logger.exception("Falha ao inicializar o esquema do banco SQLite.")
            raise

    def buscar_chaves_existentes(
        self,
        chaves: Iterable[str],
    ) -> dict[str, dict[str, Any]]:
        """Devolve as chaves já gravadas, em blocos de até 500.

        Entrada vazia não dispara consulta. Chaves repetidas na entrada
        aparecem uma vez no resultado.
        """
        unicas: list[str] = []
        vistas: set[str] = set()
        for chave in chaves:
            if chave not in vistas:
                vistas.add(chave)
                unicas.append(chave)

        if not unicas:
            return {}

        encontradas: dict[str, dict[str, Any]] = {}
        conn = self._exigir_conexao()
        try:
            for inicio in range(0, len(unicas), _TAMANHO_BLOCO_CHAVES):
                bloco = unicas[inicio : inicio + _TAMANHO_BLOCO_CHAVES]
                # Só "?" gerados aqui; os valores vão no segundo argumento.
                marcadores = ",".join("?" for _ in bloco)
                consulta = (
                    "SELECT chave_acesso, primeiro_lote, processado_em, "
                    "numero_nf, valor_total "
                    f"FROM chaves_processadas WHERE chave_acesso IN ({marcadores})"
                )
                for linha in conn.execute(consulta, bloco):
                    encontradas[linha["chave_acesso"]] = {
                        "primeiro_lote": linha["primeiro_lote"],
                        "processado_em": linha["processado_em"],
                        "numero_nf": linha["numero_nf"],
                        "valor_total": linha["valor_total"],
                    }
        except sqlite3.Error:
            logger.exception("Falha ao buscar chaves de acesso já processadas.")
            raise

        return encontradas

    def chave_ja_processada(self, chave_acesso: str) -> bool:
        """Indica se a chave de acesso já foi registrada em algum lote."""
        conn = self._exigir_conexao()
        try:
            linha = conn.execute(
                "SELECT 1 FROM chaves_processadas WHERE chave_acesso = ? LIMIT 1",
                (chave_acesso,),
            ).fetchone()
        except sqlite3.Error:
            logger.exception("Falha ao verificar se a chave de acesso já existe.")
            raise
        return linha is not None

    def registrar_execucao(
        self,
        resumo: ResumoLote,
        notas_novas: Sequence[NotaFiscal],
    ) -> int:
        """Grava o resumo do lote e as chaves novas numa única transação.

        `INSERT OR IGNORE` preserva o primeiro lote de uma chave repetida.
        Em falha, o `with` desfaz a inserção da execução e das chaves.
        """
        conn = self._exigir_conexao()
        executado_em = resumo.executado_em.isoformat()
        try:
            with conn:
                cursor = conn.execute(
                    """
                    INSERT INTO execucoes (
                        lote,
                        executado_em,
                        total_itens,
                        total_conciliadas,
                        total_divergencia_valor,
                        total_duplicadas_ou_invalidas,
                        total_sem_correspondencia,
                        valor_total_xml,
                        valor_total_financeiro,
                        valor_total_conciliado
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        resumo.lote,
                        executado_em,
                        resumo.total_itens,
                        resumo.total_conciliadas,
                        resumo.total_divergencia_valor,
                        resumo.total_duplicadas_ou_invalidas,
                        resumo.total_sem_correspondencia,
                        _texto_decimal(resumo.valor_total_xml),
                        _texto_decimal(resumo.valor_total_financeiro),
                        _texto_decimal(resumo.valor_total_conciliado),
                    ),
                )
                execucao_id = cursor.lastrowid
                if not isinstance(execucao_id, int):
                    raise sqlite3.Error(
                        "SQLite não retornou o id da execução inserida."
                    )

                if notas_novas:
                    linhas = [
                        (
                            nota.chave_acesso,
                            nota.numero,
                            nota.serie,
                            nota.emitente_cnpj,
                            _texto_decimal(nota.valor_total),
                            resumo.lote,
                            execucao_id,
                            executado_em,
                        )
                        for nota in notas_novas
                    ]
                    conn.executemany(
                        """
                        INSERT OR IGNORE INTO chaves_processadas (
                            chave_acesso,
                            numero_nf,
                            serie,
                            emitente_cnpj,
                            valor_total,
                            primeiro_lote,
                            execucao_id,
                            processado_em
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        linhas,
                    )
        except sqlite3.Error:
            logger.exception(
                "Falha ao registrar a execução do lote %s.", resumo.lote
            )
            raise

        logger.info(
            "Execução do lote %s registrada (id=%s, %s chave(s)).",
            resumo.lote,
            execucao_id,
            len(notas_novas),
        )
        return execucao_id

    def listar_execucoes(self, limite: int = 20) -> list[dict[str, Any]]:
        """Lista as execuções mais recentes, da maior id para a menor."""
        if limite < 0:
            raise ValueError("limite deve ser maior ou igual a zero.")

        conn = self._exigir_conexao()
        try:
            linhas = conn.execute(
                """
                SELECT
                    id,
                    lote,
                    executado_em,
                    total_itens,
                    total_conciliadas,
                    total_divergencia_valor,
                    total_duplicadas_ou_invalidas,
                    total_sem_correspondencia,
                    valor_total_xml,
                    valor_total_financeiro,
                    valor_total_conciliado
                FROM execucoes
                ORDER BY id DESC
                LIMIT ?
                """,
                (limite,),
            ).fetchall()
        except sqlite3.Error:
            logger.exception("Falha ao listar execuções.")
            raise

        return [dict(linha) for linha in linhas]

    def close(self) -> None:
        """Fecha a conexão. Pode ser chamado mais de uma vez."""
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def __enter__(self) -> SqliteRepository:
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.close()
