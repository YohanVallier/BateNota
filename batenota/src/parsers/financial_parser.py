"""Parser de lançamentos financeiros em CSV ou XLSX.
Financial entry parser for CSV or XLSX spreadsheets.

Todas as colunas entram como texto (`dtype=str`, `keep_default_na=False`).
Isso evita float no pandas, que cortaria zeros de CNPJ/chave e distorceria centavos.
A conversão para `Decimal` fica a cargo de `FinancialEntry`.
All columns are loaded as text (`dtype=str`, `keep_default_na=False`).
This prevents pandas from using float, which would strip CNPJ/key leading zeros
and corrupt cents. Conversion to `Decimal` is handled by `FinancialEntry`.
"""

from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd
from pydantic import ValidationError

from src.models.financial import FinancialEntry

logger = logging.getLogger("batenota.parsers.financial")

REQUIRED_COLUMNS: tuple[str, ...] = (
    "id_lancamento",
    "numero_nf",
    "cnpj_emitente",
    "fornecedor",
    "data_vencimento",
    "valor_lancado",
)
OPTIONAL_COLUMNS: tuple[str, ...] = ("chave_nfe", "serie")

# Mapeamento de colunas CSV para campos em inglês de FinancialEntry
# Mapping from CSV column names to English FinancialEntry fields
_COLUMN_TO_FIELD: dict[str, str] = {
    "id_lancamento": "entry_id",
    "chave_nfe": "nfe_key",
    "numero_nf": "invoice_number",
    "serie": "series",
    "cnpj_emitente": "issuer_cnpj",
    "fornecedor": "supplier",
    "data_vencimento": "due_date",
    "valor_lancado": "entry_amount",
}


def _summarize(exc: Exception) -> str:
    text = " ".join(str(exc).split())
    if len(text) > 500:
        return text[:500] + "..."
    return text


def _cell_text(value: object) -> str:
    """Converte a célula em texto. NaN do pandas conta como célula vazia.
    Converts a cell value to text. Pandas NaN counts as an empty cell.
    """
    if value is None or (isinstance(value, float) and value != value):
        return ""
    if isinstance(value, str):
        return value.strip()
    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass
    return str(value).strip()


def _is_empty_row(values: list[object]) -> bool:
    return all(_cell_text(value) == "" for value in values)


def _detect_separator(path: Path) -> str:
    """Escolhe `;` ou `,` pelo cabeçalho. Vírgula é o padrão.
    Picks `;` or `,` from the header line. Comma is the default.
    """
    with path.open("r", encoding="utf-8-sig", newline="") as file_obj:
        header = file_obj.readline()
    if header.count(";") > header.count(","):
        return ";"
    return ","


class FinancialParser:
    """Lê um CSV (`,` ou `;`, UTF-8) ou XLSX e devolve lançamentos tipados.
    Reads a CSV (`,` or `;`, UTF-8) or XLSX and returns typed financial entries.
    """

    def parse(self, path: Path) -> list[FinancialEntry]:
        """Converte a planilha em lançamentos. Linha inválida interrompe com o número dela.
        Converts the spreadsheet into entries. An invalid row raises with its row number.
        """
        path = Path(path)
        if not path.is_file():
            raise ValueError(f"Arquivo financeiro não encontrado: '{path}'.")

        table = self._read_table(path)
        table.columns = [str(col).strip().lower() for col in table.columns]

        missing = [col for col in REQUIRED_COLUMNS if col not in table.columns]
        if missing:
            raise ValueError(
                f"Arquivo '{path.name}' sem colunas obrigatórias: {', '.join(missing)}."
            )

        entries: list[FinancialEntry] = []
        for idx, row in table.iterrows():
            row_number = int(idx) + 2  # a linha 1 é o cabeçalho / row 1 is the header
            values = [_cell_text(value) for value in row.tolist()]
            if _is_empty_row(values):
                continue

            data = {
                _COLUMN_TO_FIELD[col]: _cell_text(row[col])
                for col in REQUIRED_COLUMNS
            }
            for col in OPTIONAL_COLUMNS:
                if col in table.columns:
                    data[_COLUMN_TO_FIELD[col]] = _cell_text(row[col])

            try:
                entries.append(FinancialEntry(**data))
            except (ValidationError, ValueError, TypeError) as exc:
                message = (
                    f"Linha {row_number} inválida em '{path.name}': {_summarize(exc)}"
                )
                logger.error(message)
                raise ValueError(message) from exc

        logger.info(
            "Financeiro lido: arquivo=%s lancamentos=%d",
            path.name,
            len(entries),
        )
        return entries

    def _read_table(self, path: Path) -> pd.DataFrame:
        suffix = path.suffix.lower()
        if suffix == ".csv":
            return self._read_csv(path)
        if suffix == ".xlsx":
            return self._read_xlsx(path)
        raise ValueError(
            f"Formato não suportado: '{path.name}'. Use .csv ou .xlsx."
        )

    def _read_csv(self, path: Path) -> pd.DataFrame:
        separator = _detect_separator(path)
        logger.info("CSV %s lido com separador %r.", path.name, separator)
        try:
            # na_filter=False mantém célula vazia como "" (chave ausente), nunca como NaN.
            # na_filter=False keeps blank cells as "" (missing key), never as NaN.
            return pd.read_csv(
                path,
                sep=separator,
                dtype=str,
                keep_default_na=False,
                na_filter=False,
                encoding="utf-8-sig",
                skip_blank_lines=False,
            )
        except UnicodeDecodeError as exc:
            raise ValueError(
                f"Arquivo '{path.name}' não está em UTF-8."
            ) from exc
        except pd.errors.ParserError as exc:
            raise ValueError(
                f"Não foi possível ler o CSV '{path.name}': {_summarize(exc)}"
            ) from exc

    def _read_xlsx(self, path: Path) -> pd.DataFrame:
        try:
            return pd.read_excel(
                path,
                dtype=str,
                keep_default_na=False,
                engine="openpyxl",
            )
        except ValueError as exc:
            raise ValueError(
                f"Não foi possível ler o XLSX '{path.name}': {_summarize(exc)}"
            ) from exc


def parse_financial(path: Path) -> list[FinancialEntry]:
    """Atalho funcional para `FinancialParser.parse`.
    Functional shortcut for `FinancialParser.parse`.
    """
    return FinancialParser().parse(path)
