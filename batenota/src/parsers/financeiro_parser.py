"""Parser de lançamentos financeiros em CSV ou XLSX.

Todas as colunas entram como texto (`dtype=str`, `keep_default_na=False`).
Isso evita float no pandas, que cortaria zeros de CNPJ/chave e distorceria centavos.
A conversão para `Decimal` fica a cargo de `LancamentoFinanceiro`.
"""

from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd
from pydantic import ValidationError

from src.models.financeiro import LancamentoFinanceiro

logger = logging.getLogger("batenota.parsers.financeiro")

COLUNAS_OBRIGATORIAS: tuple[str, ...] = (
    "id_lancamento",
    "numero_nf",
    "cnpj_emitente",
    "fornecedor",
    "data_vencimento",
    "valor_lancado",
)
COLUNAS_OPCIONAIS: tuple[str, ...] = ("chave_nfe", "serie")


def _resumir(exc: Exception) -> str:
    texto = " ".join(str(exc).split())
    if len(texto) > 500:
        return texto[:500] + "..."
    return texto


def _texto_celula(valor: object) -> str:
    """Converte a célula em texto. NaN do pandas conta como célula vazia."""
    if valor is None or (isinstance(valor, float) and valor != valor):
        return ""
    if isinstance(valor, str):
        return valor.strip()
    try:
        if pd.isna(valor):
            return ""
    except (TypeError, ValueError):
        pass
    return str(valor).strip()


def _linha_vazia(valores: list[object]) -> bool:
    return all(_texto_celula(valor) == "" for valor in valores)


def _detectar_separador(caminho: Path) -> str:
    """Escolhe `;` ou `,` pelo cabeçalho. Vírgula é o padrão."""
    with caminho.open("r", encoding="utf-8-sig", newline="") as arquivo:
        cabecalho = arquivo.readline()
    if cabecalho.count(";") > cabecalho.count(","):
        return ";"
    return ","


class FinanceiroParser:
    """Lê um CSV (`,` ou `;`, UTF-8) ou XLSX e devolve lançamentos tipados."""

    def parse(self, caminho: Path) -> list[LancamentoFinanceiro]:
        """Converte a planilha em lançamentos. Linha inválida interrompe com o número dela."""
        caminho = Path(caminho)
        if not caminho.is_file():
            raise ValueError(f"Arquivo financeiro não encontrado: '{caminho}'.")

        tabela = self._ler_tabela(caminho)
        tabela.columns = [str(coluna).strip().lower() for coluna in tabela.columns]

        faltando = [coluna for coluna in COLUNAS_OBRIGATORIAS if coluna not in tabela.columns]
        if faltando:
            raise ValueError(
                f"Arquivo '{caminho.name}' sem colunas obrigatórias: {', '.join(faltando)}."
            )

        lancamentos: list[LancamentoFinanceiro] = []
        for indice, linha in tabela.iterrows():
            numero_linha = int(indice) + 2  # a linha 1 é o cabeçalho
            valores = [_texto_celula(valor) for valor in linha.tolist()]
            if _linha_vazia(valores):
                continue

            dados = {coluna: _texto_celula(linha[coluna]) for coluna in COLUNAS_OBRIGATORIAS}
            for coluna in COLUNAS_OPCIONAIS:
                if coluna in tabela.columns:
                    dados[coluna] = _texto_celula(linha[coluna])

            try:
                lancamentos.append(LancamentoFinanceiro(**dados))
            except (ValidationError, ValueError, TypeError) as exc:
                mensagem = (
                    f"Linha {numero_linha} inválida em '{caminho.name}': {_resumir(exc)}"
                )
                logger.error(mensagem)
                raise ValueError(mensagem) from exc

        logger.info(
            "Financeiro lido: arquivo=%s lancamentos=%d",
            caminho.name,
            len(lancamentos),
        )
        return lancamentos

    def _ler_tabela(self, caminho: Path) -> pd.DataFrame:
        sufixo = caminho.suffix.lower()
        if sufixo == ".csv":
            return self._ler_csv(caminho)
        if sufixo == ".xlsx":
            return self._ler_xlsx(caminho)
        raise ValueError(
            f"Formato não suportado: '{caminho.name}'. Use .csv ou .xlsx."
        )

    def _ler_csv(self, caminho: Path) -> pd.DataFrame:
        separador = _detectar_separador(caminho)
        logger.info("CSV %s lido com separador %r.", caminho.name, separador)
        try:
            # na_filter=False mantém célula vazia como "" (chave ausente), nunca como NaN.
            return pd.read_csv(
                caminho,
                sep=separador,
                dtype=str,
                keep_default_na=False,
                na_filter=False,
                encoding="utf-8-sig",
                skip_blank_lines=False,
            )
        except UnicodeDecodeError as exc:
            raise ValueError(
                f"Arquivo '{caminho.name}' não está em UTF-8."
            ) from exc
        except pd.errors.ParserError as exc:
            raise ValueError(
                f"Não foi possível ler o CSV '{caminho.name}': {_resumir(exc)}"
            ) from exc

    def _ler_xlsx(self, caminho: Path) -> pd.DataFrame:
        try:
            return pd.read_excel(
                caminho,
                dtype=str,
                keep_default_na=False,
                engine="openpyxl",
            )
        except ValueError as exc:
            raise ValueError(
                f"Não foi possível ler o XLSX '{caminho.name}': {_resumir(exc)}"
            ) from exc


def parse_financeiro(caminho: Path) -> list[LancamentoFinanceiro]:
    """Atalho funcional para `FinanceiroParser.parse`."""
    return FinanceiroParser().parse(caminho)
