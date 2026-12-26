"""Persistência e auditoria operacional em SQLite.
Operational persistence and auditing in SQLite.

Guarda o resumo de cada lote e as chaves de NF-e já vistas, para o
conciliador não reprocessar a mesma nota. Valores monetários ficam em
TEXT (string de Decimal): SQLite REAL é ponto flutuante e perde centavos.
Stores each batch summary and previously seen NF-e access keys so the
reconciler does not reprocess the same invoice. Monetary values are stored
as TEXT (Decimal strings): SQLite REAL uses floating point and loses cents.

LGPD: só entram campos operacionais (lote, contadores, chave, CNPJ do
emitente, número, série, valor e carimbos de tempo). Nome, endereço e
outros dados pessoais não são gravados.
LGPD: only operational fields are stored (batch, counters, access key,
issuer CNPJ, number, series, amount, and timestamps). Personal data is omitted.
"""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Iterable, Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any

from src.config import settings
from src.models.nfe import Invoice
from src.models.result import BatchSummary

logger = logging.getLogger("batenota.storage.sqlite")

# SQLite limita variáveis por statement (SQLITE_MAX_VARIABLE_NUMBER).
# 500 fica folgado abaixo do teto usual (999) e evita um IN gigante.
# SQLite limits variables per statement (SQLITE_MAX_VARIABLE_NUMBER).
# 500 stays comfortably below the usual limit (999) and avoids huge IN clauses.
_KEY_CHUNK_SIZE = 500

_SQL_CREATE_RUNS = """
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

_SQL_CREATE_KEYS = """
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

_SQL_INDEX_RUN = """
CREATE INDEX IF NOT EXISTS idx_chaves_processadas_execucao_id
ON chaves_processadas (execucao_id)
"""

_SQL_INDEX_BATCH = """
CREATE INDEX IF NOT EXISTS idx_chaves_processadas_primeiro_lote
ON chaves_processadas (primeiro_lote)
"""


def _decimal_text(value: Decimal) -> str:
    """Serializa Decimal sem perder casas. Nunca usar float/REAL.
    Serializes Decimal without losing precision. Never use float/REAL.
    """
    return str(value)


class SqliteRepository:
    """Histórico local de execuções e chaves de NF-e já processadas.
    Local history of runs and previously processed NF-e access keys.

    Aceita um arquivo `.db` (cria a pasta pai se faltar) ou `":memory:"`
    para testes. No modo memória a conexão fica aberta até `close()`:
    cada `sqlite3.connect(":memory:")` novo nasceria vazio.
    Accepts a `.db` file (creates parent dir if needed) or `":memory:"`
    for tests. In memory mode the connection stays open until `close()`.
    """

    def __init__(self, db_path: Path | str | None = None) -> None:
        if db_path is None:
            target: Path | str = settings.sqlite_db_path
        else:
            target = db_path

        self._in_memory = str(target) == ":memory:"
        self._db_path: Path | str = target
        self._conn: sqlite3.Connection | None = None

        try:
            self._connect()
            self.initialize_db()
        except Exception:
            self.close()
            raise

    def _connect(self) -> None:
        """Abre a conexão e liga integridade referencial.
        Opens the SQLite connection and enables foreign key integrity.
        """
        if self._in_memory:
            target = ":memory:"
        else:
            path = Path(self._db_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            target = str(path)

        connection: sqlite3.Connection | None = None
        try:
            connection = sqlite3.connect(target)
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON;")
        except sqlite3.Error:
            if connection is not None:
                connection.close()
            logger.exception("Falha ao abrir o banco SQLite em %s.", target)
            raise

        self._conn = connection

    def _require_conn(self) -> sqlite3.Connection:
        if self._conn is None:
            raise RuntimeError("Conexão SQLite já encerrada.")
        return self._conn

    def initialize_db(self) -> None:
        """Cria tabelas e índices se ainda não existirem.
        Creates tables and indexes if they do not exist yet.
        """
        conn = self._require_conn()
        try:
            conn.execute(_SQL_CREATE_RUNS)
            conn.execute(_SQL_CREATE_KEYS)
            conn.execute(_SQL_INDEX_RUN)
            conn.execute(_SQL_INDEX_BATCH)
            conn.commit()
        except sqlite3.Error:
            logger.exception("Falha ao inicializar o esquema do banco SQLite.")
            raise

    def find_existing_keys(
        self,
        keys: Iterable[str],
    ) -> dict[str, dict[str, Any]]:
        """Devolve as chaves já gravadas, em blocos de até 500.
        Returns previously saved keys in chunks of up to 500.

        Entrada vazia não dispara consulta. Chaves repetidas na entrada
        aparecem uma vez no resultado.
        Empty input triggers no query. Duplicate input keys appear once.
        """
        unique: list[str] = []
        seen: set[str] = set()
        for key in keys:
            if key not in seen:
                seen.add(key)
                unique.append(key)

        if not unique:
            return {}

        found: dict[str, dict[str, Any]] = {}
        conn = self._require_conn()
        try:
            for start in range(0, len(unique), _KEY_CHUNK_SIZE):
                chunk = unique[start : start + _KEY_CHUNK_SIZE]
                # Só "?" gerados aqui; os valores vão no segundo argumento.
                # Only "?" placeholders are generated here; values are bound safely.
                placeholders = ",".join("?" for _ in chunk)
                query = (
                    "SELECT chave_acesso, primeiro_lote, processado_em, "
                    "numero_nf, valor_total "
                    f"FROM chaves_processadas WHERE chave_acesso IN ({placeholders})"
                )
                for row in conn.execute(query, chunk):
                    found[row["chave_acesso"]] = {
                        "primeiro_lote": row["primeiro_lote"],
                        "processado_em": row["processado_em"],
                        "numero_nf": row["numero_nf"],
                        "valor_total": row["valor_total"],
                    }
        except sqlite3.Error:
            logger.exception("Falha ao buscar chaves de acesso já processadas.")
            raise

        return found

    def is_key_processed(self, access_key: str) -> bool:
        """Indica se a chave de acesso já foi registrada em algum lote.
        Indicates whether the access key has already been recorded in any batch.
        """
        conn = self._require_conn()
        try:
            row = conn.execute(
                "SELECT 1 FROM chaves_processadas WHERE chave_acesso = ? LIMIT 1",
                (access_key,),
            ).fetchone()
        except sqlite3.Error:
            logger.exception("Falha ao verificar se a chave de acesso já existe.")
            raise
        return row is not None

    def record_run(
        self,
        summary: BatchSummary,
        new_invoices: Sequence[Invoice],
    ) -> int:
        """Grava o resumo do lote e as chaves novas numa única transação.
        Records the batch summary and new keys in a single transaction.

        `INSERT OR IGNORE` preserva o primeiro lote de uma chave repetida.
        Em falha, o `with` desfaz a inserção da execução e das chaves.
        `INSERT OR IGNORE` preserves the first batch for a repeated key.
        On failure, the `with` context rolls back both inserts.
        """
        conn = self._require_conn()
        executed_at = summary.executed_at.isoformat()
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
                        summary.batch,
                        executed_at,
                        summary.total_items,
                        summary.total_reconciled,
                        summary.total_amount_mismatch,
                        summary.total_duplicate_or_invalid,
                        summary.total_unmatched,
                        _decimal_text(summary.total_xml_amount),
                        _decimal_text(summary.total_financial_amount),
                        _decimal_text(summary.total_reconciled_amount),
                    ),
                )
                run_id = cursor.lastrowid
                if not isinstance(run_id, int):
                    raise sqlite3.Error(
                        "SQLite não retornou o id da execução inserida."
                    )

                if new_invoices:
                    rows = [
                        (
                            invoice.access_key,
                            invoice.number,
                            invoice.series,
                            invoice.issuer_cnpj,
                            _decimal_text(invoice.total_amount),
                            summary.batch,
                            run_id,
                            executed_at,
                        )
                        for invoice in new_invoices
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
                        rows,
                    )
        except sqlite3.Error:
            logger.exception(
                "Falha ao registrar a execução do lote %s.", summary.batch
            )
            raise

        logger.info(
            "Execução do lote %s registrada (id=%s, %s chave(s)).",
            summary.batch,
            run_id,
            len(new_invoices),
        )
        return run_id

    def list_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        """Lista as execuções mais recentes, da maior id para a menor.
        Lists the most recent runs, ordered from highest id to lowest.
        """
        if limit < 0:
            raise ValueError("limit deve ser maior ou igual a zero.")

        conn = self._require_conn()
        try:
            rows = conn.execute(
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
                (limit,),
            ).fetchall()
        except sqlite3.Error:
            logger.exception("Falha ao listar execuções.")
            raise

        return [dict(row) for row in rows]

    def close(self) -> None:
        """Fecha a conexão. Pode ser chamado mais de uma vez.
        Closes the connection. Safe to call more than once.
        """
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def __enter__(self) -> SqliteRepository:
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.close()
