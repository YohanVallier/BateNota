"""Testes da camada de parsers seguros (NF-e XML e financeiro).
Tests for the secure input parser layer (NF-e XML and financial spreadsheets).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from openpyxl import Workbook

from src.models.nfe import Invoice, XmlReadError
from src.parsers import FinancialParser, NFeXmlParser, parse_financial

ROOT_DIR = Path(__file__).resolve().parents[1]
SAMPLE_DIR = ROOT_DIR / "data" / "sample"
NS_NFE = "http://www.portalfiscal.inf.br/nfe"
KEY_44 = "35261110000001000190550010000010011079269199"


def _write_file(directory: Path, name: str, content: str) -> Path:
    dest = directory / name
    dest.write_text(content, encoding="utf-8")
    return dest


def _xml_nfe(
    *,
    mod: str = "55",
    amount: str | None = "1250.40",
    date_tag: str = "<dhEmi>2026-11-01T10:30:00-03:00</dhEmi>",
    wrap: bool = True,
    issuer_cnpj: str = "10.000.001/0001-90",
) -> str:
    amount_block = f"<vNF>{amount}</vNF>" if amount is not None else "<vProd>10.00</vProd>"
    body = f"""<NFe xmlns="{NS_NFE}">
  <infNFe Id="NFe{KEY_44}" versao="4.00">
    <ide>
      <mod>{mod}</mod>
      <serie>1</serie>
      <nNF>1001</nNF>
      {date_tag}
    </ide>
    <emit>
      <CNPJ>{issuer_cnpj}</CNPJ>
      <xNome>DISTRIBUIDORA EXEMPLO ALFA LTDA</xNome>
    </emit>
    <dest>
      <CNPJ>11.222.333/0001-81</CNPJ>
      <xNome>COMERCIO EXEMPLO HORIZONTE LTDA</xNome>
    </dest>
    <total>
      <ICMSTot>
        {amount_block}
      </ICMSTot>
    </total>
  </infNFe>
</NFe>"""
    if not wrap:
        return f'<?xml version="1.0" encoding="UTF-8"?>\n{body}\n'
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<nfeProc xmlns="{NS_NFE}" versao="4.00">
  {body}
  <protNFe versao="4.00">
    <infProt>
      <chNFe>{KEY_44}</chNFe>
    </infProt>
  </protNFe>
</nfeProc>
"""


def test_valid_nfe_55_xml_decimal_key_and_cnpj(tmp_path: Path) -> None:
    file_path = _write_file(tmp_path, "valid_invoice.xml", _xml_nfe())

    result = NFeXmlParser().parse_file(file_path)

    assert isinstance(result, Invoice)
    assert type(result.total_amount) is Decimal
    assert result.total_amount == Decimal("1250.40")
    assert result.total_amount.as_tuple().exponent == -2
    assert result.access_key == KEY_44
    assert len(result.access_key) == 44
    assert result.issuer_cnpj == "10000001000190"
    assert result.recipient_cnpj == "11222333000181"
    assert result.number == 1001
    assert result.series == 1
    assert result.issue_date == date(2026, 11, 1)
    assert result.source_file == "valid_invoice.xml"
    assert "/" not in result.source_file


def test_direct_nfe_xml_uses_demi_and_id_key(tmp_path: Path) -> None:
    file_path = _write_file(
        tmp_path,
        "direct_nfe.xml",
        _xml_nfe(wrap=False, date_tag="<dEmi>2026-11-01</dEmi>"),
    )

    result = NFeXmlParser().parse_file(file_path)

    assert isinstance(result, Invoice)
    assert result.access_key == KEY_44
    assert result.issue_date == date(2026, 11, 1)
    assert result.total_amount == Decimal("1250.40")


def test_corrupted_xml_returns_error_without_exception(tmp_path: Path) -> None:
    truncated = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<nfeProc xmlns="{NS_NFE}">\n'
        "  <NFe><infNFe><ide><mod>55</mod>\n"
        "<!-- truncated -->"
    )
    file_path = _write_file(tmp_path, "truncated_nfe.xml", truncated)

    result = NFeXmlParser().parse_file(file_path)

    assert isinstance(result, XmlReadError)
    assert result.source_file == "truncated_nfe.xml"
    assert result.reason


def test_xml_missing_vnf_or_non_55_model(tmp_path: Path) -> None:
    missing_amount = _write_file(tmp_path, "no_vnf.xml", _xml_nfe(amount=None))
    other_model = _write_file(tmp_path, "model_65.xml", _xml_nfe(mod="65"))
    parser = NFeXmlParser()

    amount_err = parser.parse_file(missing_amount)
    model_err = parser.parse_file(other_model)

    assert isinstance(amount_err, XmlReadError)
    assert "vNF" in amount_err.reason
    assert isinstance(model_err, XmlReadError)
    assert "55" in model_err.reason


def test_xxe_blocked_without_leaking_passwd(tmp_path: Path) -> None:
    malicious = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE nfe [
  <!ENTITY xxe SYSTEM "file:///etc/passwd">
]>
<NFe xmlns="{NS_NFE}">
  <infNFe Id="NFe{KEY_44}">
    <ide><mod>55</mod><serie>1</serie><nNF>1</nNF><dEmi>2026-11-01</dEmi></ide>
    <emit><CNPJ>10000001000190</CNPJ><xNome>&xxe;</xNome></emit>
    <dest><CNPJ>11222333000181</CNPJ><xNome>DESTINO</xNome></dest>
    <total><ICMSTot><vNF>10.00</vNF></ICMSTot></total>
  </infNFe>
</NFe>
"""
    file_path = _write_file(tmp_path, "xxe.xml", malicious)

    result = NFeXmlParser().parse_file(file_path)

    assert isinstance(result, XmlReadError)
    text = f"{result.reason} {result.source_file}"
    assert "root:" not in text
    assert "/etc/passwd" not in text
    assert "DOCTYPE" in result.reason or "ENTITY" in result.reason


def test_sample_xmls_seventeen_invoices_and_two_errors() -> None:
    xml_dir = SAMPLE_DIR / "xmls"
    filenames = sorted(item.name for item in xml_dir.glob("*.xml"))
    assert len(filenames) == 19

    invoices, errors = NFeXmlParser().parse_directory(xml_dir)

    assert len(invoices) == 17
    assert len(errors) == 2
    expected_invalid = {
        "nfe_9001_corrupted.xml",
        "nfe_9002_invalid_no_amount.xml",
    }
    assert [inv.source_file for inv in invoices] == [
        name for name in filenames if name not in expected_invalid
    ]
    assert {err.source_file for err in errors} == expected_invalid
    invoice_1001 = invoices[0]
    assert invoice_1001.source_file == "nfe_1001.xml"
    assert invoice_1001.total_amount == Decimal("1250.40")
    assert type(invoice_1001.total_amount) is Decimal
    assert all(len(inv.access_key) == 44 for inv in invoices)
    assert all(inv.issuer_cnpj.isdigit() and len(inv.issuer_cnpj) == 14 for inv in invoices)
    invoice_1014 = next(inv for inv in invoices if inv.number == 1014)
    assert invoice_1014.total_amount == Decimal("1432.10")


def test_sample_financial_csv_sixteen_entries() -> None:
    entries = FinancialParser().parse(SAMPLE_DIR / "financial.csv")

    assert len(entries) == 16
    by_id = {item.entry_id: item for item in entries}
    assert by_id["FIN-0001"].entry_amount == Decimal("1250.40")
    assert type(by_id["FIN-0001"].entry_amount) is Decimal
    assert by_id["FIN-0001"].entry_amount.as_tuple().exponent == -2
    assert by_id["FIN-0014"].entry_amount == Decimal("1432.13")
    assert by_id["FIN-0002"].issuer_cnpj == "20000002000198"
    assert by_id["FIN-0001"].nfe_key is not None
    assert len(by_id["FIN-0001"].nfe_key or "") == 44
    for entry_id in ("FIN-0010", "FIN-0011", "FIN-0012", "FIN-0016"):
        assert by_id[entry_id].nfe_key is None
    assert all(type(item.entry_amount) is Decimal for item in entries)


def test_financial_preserves_leading_zeros_reports_row_and_reads_xlsx(tmp_path: Path) -> None:
    key_with_zero = "0" + ("1234567890" * 4) + "123"
    assert len(key_with_zero) == 44

    header = (
        "id_lancamento;numero_nf;cnpj_emitente;fornecedor;"
        "data_vencimento;valor_lancado;chave_nfe\n"
    )
    valid_row = (
        f"FIN-Z;10;01234567000195;FORNECEDOR ZERO;01/11/2026;1.250,40;{key_with_zero}\n"
    )
    good_csv = tmp_path / "financial_ok.csv"
    good_csv.write_text(header + valid_row + "\n", encoding="utf-8-sig")

    parsed = parse_financial(good_csv)
    assert len(parsed) == 1
    assert parsed[0].issuer_cnpj == "01234567000195"
    assert parsed[0].nfe_key == key_with_zero
    assert parsed[0].entry_amount == Decimal("1250.40")
    assert parsed[0].due_date == date(2026, 11, 1)

    bad_csv = tmp_path / "financial_bad.csv"
    bad_csv.write_text(header + valid_row + "\n" + "FIN-BAD;;;;;;\n", encoding="utf-8-sig")
    with pytest.raises(ValueError, match=r"Linha 4 inválida"):
        FinancialParser().parse(bad_csv)

    xlsx_path = tmp_path / "financial.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.append(
        [
            "id_lancamento",
            "numero_nf",
            "cnpj_emitente",
            "fornecedor",
            "data_vencimento",
            "valor_lancado",
            "chave_nfe",
        ]
    )
    sheet.append(
        [
            "FIN-X",
            "11",
            "01234567000195",
            "FORNECEDOR XLSX",
            "2026-11-02",
            "10.50",
            key_with_zero,
        ]
    )
    workbook.save(xlsx_path)

    from_xlsx = FinancialParser().parse(xlsx_path)
    assert len(from_xlsx) == 1
    assert from_xlsx[0].issuer_cnpj == "01234567000195"
    assert from_xlsx[0].nfe_key == key_with_zero
    assert from_xlsx[0].entry_amount == Decimal("10.50")
    assert type(from_xlsx[0].entry_amount) is Decimal
