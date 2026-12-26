"""Relatório gerencial de conciliação em planilha Excel (.xlsx).
Management reconciliation report as an Excel spreadsheet (.xlsx).

Três abas fixas: Resumo_Gerencial, Pendencias e Conciliadas.
Three fixed sheets: Resumo_Gerencial, Pendencias, and Conciliadas.
O nome do arquivo só aceita caracteres seguros (anti path traversal).
Filenames allow only safe characters (path traversal protection).
Texto que o Excel abriria como fórmula ganha um apóstrofo na frente.
Text that Excel would evaluate as a formula is prefixed with an apostrophe.
Valor monetário entra como Decimal, nunca como float nem como texto.
Monetary values are written as Decimal, never float or text.
"""

from __future__ import annotations

import logging
import re
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Literal

from openpyxl import Workbook
from openpyxl.cell.cell import Cell
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from src.config import settings
from src.models.result import BatchSummary, ReconciledItem, ReconciliationStatus

logger = logging.getLogger(__name__)

# Fora desta classe vira "_": bloqueia "..", barras e separadores no nome do arquivo.
# Characters outside this class become "_": blocks "..", slashes, and separators.
_SAFE_BATCH_RE = re.compile(r"[^A-Za-z0-9_-]")
# Prefixo que o Excel trata como fórmula (CSV/formula injection).
# Prefixes treated as formulas by Excel (CSV/formula injection).
_FORMULA_PREFIXES = frozenset("=+-@\t\r")

_MONEY_FORMAT = 'R$ #,##0.00;-R$ #,##0.00'
_DATE_FORMAT = "DD/MM/YYYY"
_MIN_WIDTH = 12
_MAX_WIDTH = 48

_NAVY = "0F172A"
_INDIGO = "4F46E5"
_WHITE = "FFFFFF"
_GRAY = "475569"
_LINE = "E2E8F0"

# Cores de fundo por status de pendência (âmbar, coral, índigo em tom claro).
# Background fill colors by pending status (light amber, coral, indigo).
_PENDING_COLORS: dict[ReconciliationStatus, str] = {
    ReconciliationStatus.DIVERGENCIA_VALOR: "FEF3C7",
    ReconciliationStatus.DUPLICADA_OU_INVALIDA: "FEE2E2",
    ReconciliationStatus.SEM_CORRESPONDENCIA: "E0E7FF",
}

ColumnType = Literal["text", "integer", "date", "money"]

_COLUMNS: tuple[tuple[str, ColumnType], ...] = (
    ("Status", "text"),
    ("Origem", "text"),
    ("Nº NF", "integer"),
    ("Série", "integer"),
    ("Fornecedor", "text"),
    ("CNPJ Emitente", "text"),
    ("Data Ref.", "date"),
    ("Valor XML", "money"),
    ("Valor Financeiro", "money"),
    ("Diferença", "money"),
    ("Arquivo XML", "text"),
    ("ID Lançamento", "text"),
    ("Motivo", "text"),
)

_FONT = "Calibri"
_BORDER = Border(
    left=Side(style="thin", color=_LINE),
    right=Side(style="thin", color=_LINE),
    top=Side(style="thin", color=_LINE),
    bottom=Side(style="thin", color=_LINE),
)


def sanitize_batch_name(batch: str) -> str:
    """Reduz o lote a [A-Za-z0-9_-]. O resto vira '_' para não virar caminho.
    Sanitizes the batch name to [A-Za-z0-9_-], replacing other chars with '_'.
    """
    return _SAFE_BATCH_RE.sub("_", batch)


def _local_datetime(when: datetime) -> str:
    """DD/MM/YYYY HH:MM:SS no fuso local quando o instante traz fuso.
    DD/MM/YYYY HH:MM:SS in local timezone when the datetime is timezone-aware.
    """
    if when.tzinfo is not None and when.tzinfo.utcoffset(when) is not None:
        when = when.astimezone()
    return when.strftime("%d/%m/%Y %H:%M:%S")


def _excel_text(value: str | None) -> str | None:
    """Apóstrofo à esquerda impede o Excel de executar o texto como fórmula.
    Leading apostrophe prevents Excel from executing text as a formula.
    """
    if value is None:
        return None
    if value[:1] in _FORMULA_PREFIXES:
        return "'" + value
    return value


def _require_decimal(value: object) -> Decimal | None:
    """Recusa float: centavos em binário corrompem o valor da planilha.
    Rejects float: binary floating point corrupts spreadsheet cents.
    """
    if value is None:
        return None
    if isinstance(value, float) or not isinstance(value, Decimal):
        raise TypeError(
            "Valor monetário deve ser Decimal ou None, "
            f"recebido {type(value).__name__}."
        )
    if not value.is_finite():
        raise ValueError(f"Valor monetário não é finito: '{value}'.")
    return value


def _prepare_path(batch: str, output_dir: Path | None, extension: str) -> Path:
    """Monta o arquivo dentro de output_dir (padrão: settings.data_output_dir).
    Builds the output path strictly inside output_dir (default: settings.data_output_dir).
    """
    target = settings.data_output_dir if output_dir is None else Path(output_dir)
    target.mkdir(parents=True, exist_ok=True)
    base = target.resolve()
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"batenota_{sanitize_batch_name(batch)}_{stamp}.{extension}"
    if filename != Path(filename).name:
        raise ValueError("Nome de arquivo de relatório inválido.")
    path = (base / filename).resolve()
    if not path.is_relative_to(base):
        raise ValueError(
            "Caminho de saída rejeitado: o arquivo ficaria fora do diretório permitido."
        )
    return path


def _width_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%d/%m/%Y %H:%M:%S")
    if isinstance(value, date):
        return value.strftime("%d/%m/%Y")
    if isinstance(value, Decimal):
        return f"{value:,.2f}"
    return str(value)


def _auto_fit_columns(sheet: Worksheet) -> None:
    """Largura pelo conteúdo, presa entre o mínimo e o máximo.
    Fits column widths to content, clamped between min and max bounds.
    """
    for idx, column in enumerate(sheet.columns, start=1):
        max_len = 0
        for cell in column:
            length = len(_width_text(cell.value))
            if length > max_len:
                max_len = length
        width = min(max(max_len + 2, _MIN_WIDTH), _MAX_WIDTH)
        sheet.column_dimensions[get_column_letter(idx)].width = width


def _column_value(item: ReconciledItem, header: str) -> object:
    if header == "Status":
        return item.status.value
    if header == "Origem":
        return item.origin
    if header == "Nº NF":
        return item.invoice_number
    if header == "Série":
        return item.series
    if header == "Fornecedor":
        return item.supplier
    if header == "CNPJ Emitente":
        return item.issuer_cnpj
    if header == "Data Ref.":
        return item.reference_date
    if header == "Valor XML":
        return item.xml_amount
    if header == "Valor Financeiro":
        return item.financial_amount
    if header == "Diferença":
        return item.amount_diff
    if header == "Arquivo XML":
        return item.xml_file
    if header == "ID Lançamento":
        return item.entry_id
    if header == "Motivo":
        return item.reason
    raise ValueError(f"Coluna desconhecida: {header}.")


def _write_cell(cell: Cell, col_type: ColumnType, value: object) -> None:
    """Grava um campo. Inteiro e Decimal não passam pela sanitização de texto.
    Writes a cell value. Integer and Decimal bypass text sanitization.
    """
    if col_type == "text":
        if value is not None and not isinstance(value, str):
            raise TypeError(
                f"Coluna de texto recebeu {type(value).__name__}."
            )
        cell.value = _excel_text(value)
        cell.alignment = Alignment(vertical="center", wrap_text=(cell.column == 13))
        return

    if col_type == "integer":
        if value is None:
            cell.value = None
            return
        if isinstance(value, bool) or not isinstance(value, int):
            raise TypeError(
                f"Coluna inteira recebeu {type(value).__name__}."
            )
        cell.value = value
        cell.alignment = Alignment(horizontal="right", vertical="center")
        return

    if col_type == "money":
        cell.value = _require_decimal(value)
        cell.number_format = _MONEY_FORMAT
        cell.alignment = Alignment(horizontal="right", vertical="center")
        return

    if col_type == "date":
        if value is not None and not isinstance(value, date):
            raise TypeError(
                f"Coluna de data recebeu {type(value).__name__}."
            )
        # date entra como data nativa; datetime.date não é texto com hífen.
        # date is stored as a native Excel date rather than hyphenated text.
        cell.value = value
        if value is not None:
            cell.number_format = _DATE_FORMAT
        cell.alignment = Alignment(horizontal="center", vertical="center")
        return

    raise ValueError(f"Tipo de coluna desconhecido: {col_type}.")


def _fill_summary(sheet: Worksheet, summary: BatchSummary) -> None:
    sheet.sheet_properties.tabColor = _NAVY
    sheet.sheet_view.showGridLines = False
    sheet.merge_cells("A1:B1")
    title = sheet["A1"]
    title.value = "BateNota — Relatório de Conciliação de NF-e"
    title.font = Font(name=_FONT, size=16, bold=True, color=_WHITE)
    title.fill = PatternFill("solid", fgColor=_NAVY)
    title.alignment = Alignment(horizontal="left", vertical="center")
    sheet["B1"].fill = PatternFill("solid", fgColor=_NAVY)
    sheet.row_dimensions[1].height = 30

    label_font = Font(name=_FONT, bold=True, color=_NAVY)
    sheet["A2"] = "Lote"
    sheet["A2"].font = label_font
    sheet["B2"] = _excel_text(summary.batch)
    sheet["A3"] = "Data/Hora"
    sheet["A3"].font = label_font
    sheet["B3"] = _local_datetime(summary.executed_at)

    header_font = Font(name=_FONT, bold=True, color=_WHITE)
    header_fill = PatternFill("solid", fgColor=_INDIGO)
    sheet["A5"] = "Indicador"
    sheet["B5"] = "Valor"
    for col_ref in ("A5", "B5"):
        sheet[col_ref].font = header_font
        sheet[col_ref].fill = header_fill

    pending_total = (
        summary.total_amount_mismatch
        + summary.total_duplicate_or_invalid
        + summary.total_unmatched
    )
    metrics: tuple[tuple[str, object, ColumnType], ...] = (
        ("Total Itens", summary.total_items, "integer"),
        ("Conciliadas", summary.total_reconciled, "integer"),
        ("Pendências (total)", pending_total, "integer"),
        ("Divergência Valor", summary.total_amount_mismatch, "integer"),
        ("Duplicadas/XML Inválido", summary.total_duplicate_or_invalid, "integer"),
        ("Sem Correspondência", summary.total_unmatched, "integer"),
        ("Valor Total XML", summary.total_xml_amount, "money"),
        ("Valor Total Financeiro", summary.total_financial_amount, "money"),
        ("Valor Total Conciliado", summary.total_reconciled_amount, "money"),
    )
    name_font = Font(name=_FONT, color=_NAVY)
    value_font = Font(name=_FONT, bold=True, color=_NAVY)
    for offset, (name, value, col_type) in enumerate(metrics):
        row = 6 + offset
        name_cell = sheet.cell(row, 1, name)
        name_cell.font = name_font
        name_cell.border = _BORDER
        val_cell = sheet.cell(row, 2)
        _write_cell(val_cell, col_type, value)
        val_cell.font = value_font
        val_cell.border = _BORDER

    sheet.merge_cells("A16:B16")
    note = sheet["A16"]
    note.value = (
        "LGPD: uso interno. Relatório operacional sem chave de acesso. "
        "Não encaminhar fora da equipe responsável."
    )
    note.font = Font(name=_FONT, size=9, italic=True, color=_GRAY)
    note.alignment = Alignment(wrap_text=True, vertical="center")
    sheet.row_dimensions[16].height = 32
    _auto_fit_columns(sheet)


def _fill_items(
    sheet: Worksheet,
    items: list[ReconciledItem],
    *,
    color_status: bool,
) -> None:
    header_fill = PatternFill("solid", fgColor=_NAVY)
    header_font = Font(name=_FONT, bold=True, color=_WHITE)
    header_align = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for col, (header, _col_type) in enumerate(_COLUMNS, start=1):
        cell = sheet.cell(1, col, header)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = header_align
        cell.border = _BORDER
    sheet.row_dimensions[1].height = 22

    for row_idx, item in enumerate(items, start=2):
        for col, (header, col_type) in enumerate(_COLUMNS, start=1):
            cell = sheet.cell(row_idx, col)
            _write_cell(cell, col_type, _column_value(item, header))
            cell.border = _BORDER
            cell.font = Font(name=_FONT, color=_NAVY)
        if color_status:
            color = _PENDING_COLORS.get(item.status)
            if color is not None:
                fill = PatternFill("solid", fgColor=color)
                for col in range(1, len(_COLUMNS) + 1):
                    sheet.cell(row_idx, col).fill = fill

    sheet.freeze_panes = "A2"
    last_row = max(sheet.max_row, 1)
    sheet.auto_filter.ref = f"A1:{get_column_letter(len(_COLUMNS))}{last_row}"
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
    sheet.page_setup.horizontalCentered = True
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.print_title_rows = "1:1"
    sheet.oddFooter.center.text = "BateNota — uso interno"
    _auto_fit_columns(sheet)


def _build_workbook(workbook: Workbook, summary: BatchSummary) -> None:
    summary_sheet = workbook.active
    summary_sheet.title = "Resumo_Gerencial"
    pending_sheet = workbook.create_sheet("Pendencias")
    reconciled_sheet = workbook.create_sheet("Conciliadas")
    workbook.properties.title = "BateNota — Relatório de Conciliação de NF-e"
    workbook.properties.creator = "BateNota"

    _fill_summary(summary_sheet, summary)
    _fill_items(pending_sheet, summary.pending_items, color_status=True)
    _fill_items(
        reconciled_sheet,
        [item for item in summary.items if item.status == ReconciliationStatus.CONCILIADA],
        color_status=False,
    )
    pending_sheet.sheet_properties.tabColor = "D97706"
    reconciled_sheet.sheet_properties.tabColor = "059669"


class ExcelReporter:
    """Gera a planilha local do lote e devolve o caminho do .xlsx.
    Generates the local Excel workbook for the batch and returns its path.
    """

    def generate(self, summary: BatchSummary, output_dir: Path | None = None) -> Path:
        path = _prepare_path(summary.batch, output_dir, "xlsx")
        workbook = Workbook()
        try:
            _build_workbook(workbook, summary)
            workbook.save(path)
        finally:
            workbook.close()
        logger.info(
            "Relatório Excel gerado: %s | lote=%s | itens=%d | pendencias=%d | conciliadas=%d",
            path,
            summary.batch,
            summary.total_items,
            summary.total_items - summary.total_reconciled,
            summary.total_reconciled,
        )
        return path
