"""Testes do motor de conciliação. O histórico fica só em SQLite `:memory:`.
Tests for the reconciliation engine. History is stored strictly in SQLite `:memory:`.
"""

from __future__ import annotations

import shutil
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from src.models.financial import FinancialEntry
from src.models.nfe import Invoice, XmlReadError
from src.models.result import ReconciliationStatus
from src.services import ReconcilerService
from src.storage.sqlite_repo import SqliteRepository

ROOT_DIR = Path(__file__).resolve().parents[1]
SAMPLE_DIR = ROOT_DIR / "data" / "sample"

CNPJ_A = "10000001000190"
CNPJ_B = "20000002000198"
CNPJ_DEST = "11222333000181"
KEY_A = "1" * 44
KEY_B = "2" * 44
KEY_C = "3" * 44


def _invoice(**overrides: object) -> Invoice:
    data: dict[str, object] = {
        "access_key": KEY_A,
        "number": 1001,
        "series": 1,
        "issue_date": date(2026, 11, 1),
        "issuer_cnpj": CNPJ_A,
        "issuer_name": "FORNECEDOR EXEMPLO",
        "recipient_cnpj": CNPJ_DEST,
        "recipient_name": "DESTINATARIO EXEMPLO",
        "total_amount": Decimal("100.00"),
        "source_file": "nfe_1001.xml",
    }
    data.update(overrides)
    return Invoice(**data)


def _entry(**overrides: object) -> FinancialEntry:
    data: dict[str, object] = {
        "entry_id": "FIN-0001",
        "nfe_key": KEY_A,
        "invoice_number": 1001,
        "series": 1,
        "issuer_cnpj": CNPJ_A,
        "supplier": "FORNECEDOR EXEMPLO",
        "due_date": date(2026, 11, 1),
        "entry_amount": Decimal("100.00"),
    }
    data.update(overrides)
    return FinancialEntry(**data)


def _service(
    repo: SqliteRepository,
    tolerance: str = "0.00",
) -> ReconcilerService:
    return ReconcilerService(repo, value_tolerance=Decimal(tolerance))


def test_sample_zero_tolerance_counts() -> None:
    with SqliteRepository(":memory:") as repo:
        summary = _service(repo).process_directory("lote-amostra", SAMPLE_DIR)

    assert summary.total_items == 20
    assert summary.total_reconciled == 13
    assert summary.total_amount_mismatch == 2
    assert summary.total_duplicate_or_invalid == 3
    assert summary.total_unmatched == 2
    assert (
        summary.total_reconciled
        + summary.total_amount_mismatch
        + summary.total_duplicate_or_invalid
        + summary.total_unmatched
    ) == summary.total_items
    assert type(summary.total_xml_amount) is Decimal
    assert type(summary.total_financial_amount) is Decimal
    assert type(summary.total_reconciled_amount) is Decimal

    invalid_files = {
        item.xml_file
        for item in summary.items
        if item.origin == "XML_INVALIDO"
    }
    assert invalid_files == {
        "nfe_9001_corrupted.xml",
        "nfe_9002_invalid_no_amount.xml",
    }
    assert all(
        item.status == ReconciliationStatus.DUPLICADA_OU_INVALIDA
        for item in summary.items
        if item.origin == "XML_INVALIDO"
    )


def test_nf_1014_three_cents_mismatch_respects_tolerance() -> None:
    with SqliteRepository(":memory:") as repo:
        strict_summary = _service(repo, "0.00").process_directory(
            "strict", SAMPLE_DIR, persist=False
        )
        tolerant_summary = _service(repo, "0.05").process_directory(
            "tolerant", SAMPLE_DIR, persist=False
        )

    strict_item = next(item for item in strict_summary.items if item.invoice_number == 1014)
    tolerant_item = next(item for item in tolerant_summary.items if item.invoice_number == 1014)
    assert strict_item.status == ReconciliationStatus.DIVERGENCIA_VALOR
    assert strict_item.amount_diff == Decimal("-0.03")
    assert tolerant_item.status == ReconciliationStatus.CONCILIADA
    assert tolerant_item.amount_diff == Decimal("-0.03")


def test_second_run_flags_historical_duplicate() -> None:
    invoice = _invoice()
    entry = _entry()
    with SqliteRepository(":memory:") as repo:
        service = _service(repo)
        first = service.reconcile("lote-1", [invoice], [], [entry])
        second = service.reconcile("lote-2", [invoice], [], [entry])

    assert first.total_reconciled == 1
    repeated = next(
        item
        for item in second.items
        if item.invoice_number == 1001 and item.origin == "APENAS_XML"
    )
    assert repeated.status == ReconciliationStatus.DUPLICADA_OU_INVALIDA
    assert repeated.entry_id is None
    assert "lote-1" in repeated.reason
    assert first.executed_at.isoformat() in repeated.reason

    entry_item = next(item for item in second.items if item.entry_id == "FIN-0001")
    assert entry_item.status == ReconciliationStatus.SEM_CORRESPONDENCIA
    assert entry_item.origin == "APENAS_FINANCEIRO"
    assert second.total_reconciled == 0


@pytest.mark.parametrize("nfe_key", [None, ""])
def test_composite_key_match_when_nfe_key_missing(nfe_key: str | None) -> None:
    invoice = _invoice(
        access_key=KEY_B,
        number=2001,
        series=2,
        issuer_cnpj=CNPJ_B,
        total_amount=Decimal("50.00"),
        source_file="nfe_2001.xml",
    )
    entry = _entry(
        entry_id="FIN-COMP",
        nfe_key=nfe_key,
        invoice_number=2001,
        series=2,
        issuer_cnpj=CNPJ_B,
        entry_amount=Decimal("50.00"),
    )

    with SqliteRepository(":memory:") as repo:
        summary = _service(repo).reconcile("lote-composta", [invoice], [], [entry])

    assert summary.total_items == 1
    assert summary.total_reconciled == 1
    item = summary.items[0]
    assert item.status == ReconciliationStatus.CONCILIADA
    assert item.origin == "XML_E_FINANCEIRO"
    assert item.entry_id == "FIN-COMP"
    assert item.access_key == KEY_B
    assert item.amount_diff == Decimal("0.00")
    assert type(item.amount_diff) is Decimal


def test_unmatched_both_sides_and_invalid_xml() -> None:
    invoice = _invoice(source_file="so_xml.xml", number=3001, access_key=KEY_A)
    entry = _entry(
        entry_id="FIN-ORFAO",
        nfe_key=None,
        invoice_number=3002,
        series=1,
        issuer_cnpj=CNPJ_B,
        entry_amount=Decimal("80.00"),
    )
    error = XmlReadError(
        source_file="quebrado.xml",
        reason="XML malformado ou truncado: teste isolado",
        access_key=None,
    )

    with SqliteRepository(":memory:") as repo:
        summary = _service(repo).reconcile("lote-orfao", [invoice], [error], [entry])

    assert summary.total_items == 3
    assert summary.total_unmatched == 2
    assert summary.total_duplicate_or_invalid == 1
    assert summary.total_reconciled == 0

    by_origin = {item.origin: item for item in summary.items}
    invalid = by_origin["XML_INVALIDO"]
    assert invalid.status == ReconciliationStatus.DUPLICADA_OU_INVALIDA
    assert invalid.xml_file == "quebrado.xml"
    assert "malformado" in invalid.reason

    xml_only = by_origin["APENAS_XML"]
    assert xml_only.status == ReconciliationStatus.SEM_CORRESPONDENCIA
    assert xml_only.xml_file == "so_xml.xml"
    assert xml_only.xml_amount == Decimal("100.00")
    assert xml_only.financial_amount is None

    fin_only = by_origin["APENAS_FINANCEIRO"]
    assert fin_only.status == ReconciliationStatus.SEM_CORRESPONDENCIA
    assert fin_only.entry_id == "FIN-ORFAO"
    assert fin_only.invoice_number == 3002
    assert fin_only.financial_amount == Decimal("80.00")
    assert fin_only.xml_file is None


def test_access_key_has_priority_over_composite_key() -> None:
    invoice = _invoice(
        access_key=KEY_C,
        number=3001,
        source_file="nfe_3001.xml",
        total_amount=Decimal("80.00"),
    )
    # Listado primeiro de propósito: a composta não pode ganhar da chave.
    # Intentionally listed first: composite key must not beat the access key.
    by_composite = _entry(
        entry_id="FIN-COMPOSTA",
        nfe_key=KEY_B,
        invoice_number=3001,
        series=1,
        issuer_cnpj=CNPJ_A,
        entry_amount=Decimal("1.00"),
    )
    by_key = _entry(
        entry_id="FIN-CHAVE",
        nfe_key=KEY_C,
        invoice_number=9999,
        series=9,
        issuer_cnpj=CNPJ_B,
        entry_amount=Decimal("80.00"),
    )

    with SqliteRepository(":memory:") as repo:
        summary = _service(repo).reconcile(
            "lote-prio",
            [invoice],
            [],
            [by_composite, by_key],
        )

    matched = next(
        item for item in summary.items if item.status == ReconciliationStatus.CONCILIADA
    )
    assert matched.entry_id == "FIN-CHAVE"
    orphan = next(item for item in summary.items if item.origin == "APENAS_FINANCEIRO")
    assert orphan.entry_id == "FIN-COMPOSTA"


def test_in_batch_duplicate_does_not_consume_second_entry() -> None:
    first = _invoice(source_file="b.xml")
    second = _invoice(source_file="a.xml")
    entries = [
        _entry(entry_id="FIN-1"),
        _entry(entry_id="FIN-2"),
    ]

    with SqliteRepository(":memory:") as repo:
        summary = _service(repo).reconcile("lote-dup", [first, second], [], entries)

    assert summary.total_reconciled == 1
    assert summary.total_duplicate_or_invalid == 1
    assert summary.total_unmatched == 1
    matched = next(
        item for item in summary.items if item.status == ReconciliationStatus.CONCILIADA
    )
    duplicate = next(
        item
        for item in summary.items
        if item.status == ReconciliationStatus.DUPLICADA_OU_INVALIDA
    )
    assert matched.xml_file == "a.xml"
    assert duplicate.xml_file == "b.xml"
    assert duplicate.origin == "APENAS_XML"
    assert "a.xml" in duplicate.reason
    assert duplicate.entry_id is None
    orphan = next(item for item in summary.items if item.origin == "APENAS_FINANCEIRO")
    assert orphan.entry_id == "FIN-2"


def test_persist_false_does_not_save_key_in_history() -> None:
    invoice = _invoice()
    entry = _entry()
    with SqliteRepository(":memory:") as repo:
        service = _service(repo)
        service.reconcile("lote-a", [invoice], [], [entry], persist=False)
        second = service.reconcile("lote-b", [invoice], [], [entry], persist=False)

    assert second.total_reconciled == 1
    assert second.total_duplicate_or_invalid == 0


def test_exact_tolerance_matches_and_one_cent_above_mismatches() -> None:
    invoice = _invoice(total_amount=Decimal("10.05"), access_key=KEY_A)
    at_limit = _entry(entry_amount=Decimal("10.00"), nfe_key=KEY_A)
    above = _invoice(
        total_amount=Decimal("10.06"),
        access_key=KEY_B,
        number=1002,
        source_file="nfe_1002.xml",
    )
    entry_above = _entry(
        entry_id="FIN-2",
        nfe_key=KEY_B,
        invoice_number=1002,
        entry_amount=Decimal("10.00"),
    )

    with SqliteRepository(":memory:") as repo:
        summary = _service(repo, "0.05").reconcile(
            "lote-limite",
            [invoice, above],
            [],
            [at_limit, entry_above],
            persist=False,
        )

    by_number = {item.invoice_number: item for item in summary.items}
    assert by_number[1001].status == ReconciliationStatus.CONCILIADA
    assert by_number[1001].amount_diff == Decimal("0.05")
    assert by_number[1002].status == ReconciliationStatus.DIVERGENCIA_VALOR
    assert by_number[1002].amount_diff == Decimal("0.06")


def test_tolerance_rejects_float_and_negative_value() -> None:
    with SqliteRepository(":memory:") as repo:
        with pytest.raises(TypeError):
            ReconcilerService(repo, value_tolerance=0.05)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            ReconcilerService(repo, value_tolerance=Decimal("-0.01"))


def test_empty_batch_produces_zero_summary() -> None:
    with SqliteRepository(":memory:") as repo:
        summary = _service(repo).reconcile("lote-vazio", [], [], [])

    assert summary.total_items == 0
    assert summary.total_reconciled_amount == Decimal("0.00")
    assert summary.items == []


def test_process_directory_without_xmls_subfolder(tmp_path: Path) -> None:
    src_xml = SAMPLE_DIR / "xmls" / "nfe_1001.xml"
    shutil.copy(src_xml, tmp_path / "nfe_1001.xml")
    (tmp_path / "contas.csv").write_text(
        "id_lancamento,chave_nfe,numero_nf,serie,cnpj_emitente,fornecedor,"
        "data_vencimento,valor_lancado\n"
        "FIN-0001,35261110000001000190550010000010011079269199,1001,1,"
        "10000001000190,DISTRIBUIDORA EXEMPLO ALFA LTDA,2026-11-01,1250.40\n",
        encoding="utf-8",
    )

    with SqliteRepository(":memory:") as repo:
        summary = _service(repo).process_directory("lote-plano", tmp_path)

    assert summary.total_reconciled == 1
    assert summary.total_items == 1
    assert summary.items[0].xml_file == "nfe_1001.xml"
    assert summary.items[0].xml_amount == Decimal("1250.40")


def test_process_directory_prioritizes_financial_csv(tmp_path: Path) -> None:
    xml_dir = tmp_path / "xmls"
    xml_dir.mkdir()
    shutil.copy(SAMPLE_DIR / "xmls" / "nfe_1001.xml", xml_dir / "nfe_1001.xml")
    (tmp_path / "outro.csv").write_text("id_lancamento\n", encoding="utf-8")
    (tmp_path / "financial.csv").write_text(
        "id_lancamento,chave_nfe,numero_nf,serie,cnpj_emitente,fornecedor,"
        "data_vencimento,valor_lancado\n"
        "FIN-0001,35261110000001000190550010000010011079269199,1001,1,"
        "10000001000190,DISTRIBUIDORA EXEMPLO ALFA LTDA,2026-11-01,1250.40\n",
        encoding="utf-8",
    )

    with SqliteRepository(":memory:") as repo:
        summary = _service(repo).process_directory("lote-csv", tmp_path, persist=False)

    assert summary.total_reconciled == 1


def test_missing_or_ambiguous_financial_or_missing_directory(tmp_path: Path) -> None:
    with SqliteRepository(":memory:") as repo:
        service = _service(repo)
        with pytest.raises(FileNotFoundError, match="não encontrado"):
            service.process_directory("lote", tmp_path / "ausente")

        (tmp_path / "xmls").mkdir()
        with pytest.raises(FileNotFoundError, match="Nenhum arquivo financeiro"):
            service.process_directory("lote", tmp_path)

        (tmp_path / "a.csv").write_text("x", encoding="utf-8")
        (tmp_path / "b.xlsx").write_text("x", encoding="utf-8")
        with pytest.raises(FileNotFoundError, match="ambíguo"):
            service.process_directory("lote", tmp_path)
