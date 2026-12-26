"""Testes dos relatórios locais. Saída só em tmp_path; histórico em memória.
Tests for local reports. Outputs go to tmp_path only; history stays in memory.
"""

from __future__ import annotations

import re
from decimal import Decimal
from pathlib import Path

import pytest
from openpyxl import load_workbook

from src.models.result import BatchSummary, ReconciledItem, ReconciliationStatus
from src.reporters import ExcelReporter, HtmlReporter
from src.reporters.html_reporter import format_money_br
from src.services import ReconcilerService
from src.storage.sqlite_repo import SqliteRepository

ROOT_DIR = Path(__file__).resolve().parents[1]
SAMPLE_DIR = ROOT_DIR / "data" / "sample"

_EXCEL_NAME_RE = re.compile(r"batenota_[A-Za-z0-9_-]+_\d{8}_\d{6}\.xlsx")
_HTML_NAME_RE = re.compile(r"batenota_[A-Za-z0-9_-]+_\d{8}_\d{6}\.html")

_PENDING_COLORS = {
    "DIVERGENCIA_VALOR": "FEF3C7",
    "DUPLICADA_OU_INVALIDA": "FEE2E2",
    "SEM_CORRESPONDENCIA": "E0E7FF",
}


def _sample_summary(batch: str = "lote-amostra") -> BatchSummary:
    with SqliteRepository(":memory:") as repo:
        return ReconcilerService(
            repo,
            value_tolerance=Decimal("0.00"),
        ).process_directory(batch, SAMPLE_DIR, persist=False)


def _cell_rgb(cell: object) -> str:
    rgb = getattr(getattr(cell, "fill", None), "fgColor", None)
    text = "" if rgb is None or rgb.rgb is None else str(rgb.rgb)
    return text[-6:].upper()


def test_format_money_br_standard_and_rejects_float() -> None:
    assert format_money_br(Decimal("1250.40")) == "R$ 1.250,40"
    assert format_money_br(Decimal("-5")) == "-R$ 5,00"
    assert format_money_br(None) == "-"
    with pytest.raises(TypeError):
        format_money_br(1.5)  # type: ignore[arg-type]


def test_excel_sample_sheets_counts_and_currency(tmp_path: Path) -> None:
    summary = _sample_summary()
    path = ExcelReporter().generate(summary, tmp_path)

    assert path.exists()
    assert path.parent.resolve() == tmp_path.resolve()
    assert _EXCEL_NAME_RE.fullmatch(path.name)
    assert path.resolve().is_relative_to(tmp_path.resolve())

    workbook = load_workbook(path)
    try:
        assert workbook.sheetnames == ["Resumo_Gerencial", "Pendencias", "Conciliadas"]
        assert workbook["Resumo_Gerencial"]["A1"].value == (
            "BateNota — Relatório de Conciliação de NF-e"
        )

        pending_sheet = workbook["Pendencias"]
        reconciled_sheet = workbook["Conciliadas"]
        assert pending_sheet.max_row == 8
        assert reconciled_sheet.max_row == 14
        assert pending_sheet.freeze_panes == "A2"
        assert reconciled_sheet.freeze_panes == "A2"
        assert pending_sheet.auto_filter.ref == "A1:M8"
        assert reconciled_sheet.auto_filter.ref == "A1:M14"

        header = [cell.value for cell in pending_sheet[1]]
        assert header == [cell.value for cell in reconciled_sheet[1]]
        assert header[0] == "Status"
        assert header[4] == "Fornecedor"
        assert header[9] == "Diferença"

        saw_money = False
        saw_negative = False
        for sheet in (pending_sheet, reconciled_sheet):
            for row in sheet.iter_rows(min_row=2, min_col=8, max_col=10):
                for cell in row:
                    if cell.value is None:
                        continue
                    assert isinstance(cell.value, (int, float, Decimal))
                    assert not isinstance(cell.value, str)
                    assert "R$" in cell.number_format
                    saw_money = True
                    if cell.column == 10 and cell.value < 0:
                        saw_negative = True
        assert saw_money
        assert saw_negative

        seen_statuses: set[str] = set()
        for row in pending_sheet.iter_rows(min_row=2, max_col=1):
            status_val = row[0].value
            assert status_val in _PENDING_COLORS
            assert _cell_rgb(row[0]) == _PENDING_COLORS[status_val]
            seen_statuses.add(str(status_val))
        assert seen_statuses == set(_PENDING_COLORS)

        for sheet in (pending_sheet, reconciled_sheet, workbook["Resumo_Gerencial"]):
            for dim in sheet.column_dimensions.values():
                if dim.width is None:
                    continue
                assert 12 <= dim.width <= 48
    finally:
        workbook.close()


def test_excel_formula_injection_prefixes_apostrophe(tmp_path: Path) -> None:
    payload = "=CMD|' /C calc'!A0"
    item = ReconciledItem(
        status=ReconciliationStatus.DIVERGENCIA_VALOR,
        origin="XML_E_FINANCEIRO",
        reason="Tentativa de fórmula na célula de fornecedor.",
        supplier=payload,
        invoice_number=9000,
        series=1,
        xml_amount=Decimal("10.00"),
        financial_amount=Decimal("15.00"),
        amount_diff=Decimal("-5.00"),
    )
    summary = BatchSummary.create(batch="injecao", items=[item])
    path = ExcelReporter().generate(summary, tmp_path)

    workbook = load_workbook(path)
    try:
        supplier = workbook["Pendencias"]["E2"].value
        assert isinstance(supplier, str)
        assert supplier.startswith("'")
        assert supplier == "'" + payload

        diff = workbook["Pendencias"]["J2"].value
        assert isinstance(diff, (int, float, Decimal))
        assert not isinstance(diff, str)
        assert diff < 0
        assert "R$" in workbook["Pendencias"]["J2"].number_format
    finally:
        workbook.close()


def test_html_sample_contains_totals_and_br_currency(tmp_path: Path) -> None:
    summary = _sample_summary()
    path = HtmlReporter().generate(summary, tmp_path)
    html = path.read_text(encoding="utf-8")

    assert path.exists()
    assert path.parent.resolve() == tmp_path.resolve()
    assert _HTML_NAME_RE.fullmatch(path.name)
    assert "BateNota" in html
    assert "Total Itens" in html
    assert str(summary.total_items) in html
    assert str(summary.total_reconciled) in html
    assert "Pendências (Ação Necessária)" in html
    assert format_money_br(summary.total_xml_amount) in html
    assert format_money_br(summary.total_financial_amount) in html
    assert format_money_br(summary.total_reconciled_amount) in html
    assert "-R$ 5,00" in html
    assert "-R$ 0,03" in html
    assert "@media print" in html


def test_html_escapes_xss_in_supplier(tmp_path: Path) -> None:
    item = ReconciledItem(
        status=ReconciliationStatus.SEM_CORRESPONDENCIA,
        origin="APENAS_XML",
        reason="Fornecedor com marcação perigosa.",
        supplier="<script>alert('xss')</script>",
        xml_file="nfe_xss.xml",
    )
    summary = BatchSummary.create(batch="xss-lote", items=[item])
    path = HtmlReporter().generate(summary, tmp_path)
    html = path.read_text(encoding="utf-8")

    assert "&lt;script&gt;" in html
    assert "<script>" not in html
    assert "<script>" not in html.lower()


def test_malicious_batch_stays_inside_tmp_path(tmp_path: Path) -> None:
    summary = _sample_summary("../../evil/lote")
    excel = ExcelReporter().generate(summary, tmp_path)
    html = HtmlReporter().generate(summary, tmp_path)
    base = tmp_path.resolve()

    for path in (excel, html):
        resolved = path.resolve()
        assert resolved.is_relative_to(base)
        assert resolved.parent == base
        assert ".." not in path.name
        assert "/" not in path.name
        assert "\\" not in path.name

    assert _EXCEL_NAME_RE.fullmatch(excel.name)
    assert _HTML_NAME_RE.fullmatch(html.name)
    assert "evil_lote" in excel.name
    assert "evil_lote" in html.name
