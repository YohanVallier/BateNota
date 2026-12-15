"""Testes dos relatórios locais. Saída só em tmp_path; histórico em memória."""

from __future__ import annotations

import re
from decimal import Decimal
from pathlib import Path

import pytest
from openpyxl import load_workbook

from src.models.resultado import ItemConciliado, ResumoLote, StatusConciliacao
from src.reporters import ExcelReporter, HtmlReporter
from src.reporters.html_reporter import formatar_money_br
from src.services import ConciliadorService
from src.storage.sqlite_repo import SqliteRepository

RAIZ = Path(__file__).resolve().parents[1]
AMOSTRA = RAIZ / "data" / "sample"

_NOME_EXCEL = re.compile(r"batenota_[A-Za-z0-9_-]+_\d{8}_\d{6}\.xlsx")
_NOME_HTML = re.compile(r"batenota_[A-Za-z0-9_-]+_\d{8}_\d{6}\.html")

_CORES_PENDENCIA = {
    "DIVERGENCIA_VALOR": "FEF3C7",
    "DUPLICADA_OU_INVALIDA": "FEE2E2",
    "SEM_CORRESPONDENCIA": "E0E7FF",
}


def _resumo_amostra(lote: str = "lote-amostra") -> ResumoLote:
    with SqliteRepository(":memory:") as repo:
        return ConciliadorService(
            repo,
            tolerancia_valor=Decimal("0.00"),
        ).processar_diretorio(lote, AMOSTRA, persistir=False)


def _cor_rgb(celula: object) -> str:
    rgb = getattr(getattr(celula, "fill", None), "fgColor", None)
    texto = "" if rgb is None or rgb.rgb is None else str(rgb.rgb)
    return texto[-6:].upper()


def test_formatar_money_br_padrao_e_recusa_float() -> None:
    assert formatar_money_br(Decimal("1250.40")) == "R$ 1.250,40"
    assert formatar_money_br(Decimal("-5")) == "-R$ 5,00"
    assert formatar_money_br(None) == "-"
    with pytest.raises(TypeError):
        formatar_money_br(1.5)  # type: ignore[arg-type]


def test_excel_amostra_abas_contagens_e_moeda(tmp_path: Path) -> None:
    resumo = _resumo_amostra()
    caminho = ExcelReporter().gerar(resumo, tmp_path)

    assert caminho.exists()
    assert caminho.parent.resolve() == tmp_path.resolve()
    assert _NOME_EXCEL.fullmatch(caminho.name)
    assert caminho.resolve().is_relative_to(tmp_path.resolve())

    planilha = load_workbook(caminho)
    try:
        assert planilha.sheetnames == ["Resumo_Gerencial", "Pendencias", "Conciliadas"]
        assert planilha["Resumo_Gerencial"]["A1"].value == (
            "BateNota — Relatório de Conciliação de NF-e"
        )

        pendencias = planilha["Pendencias"]
        conciliadas = planilha["Conciliadas"]
        assert pendencias.max_row == 8
        assert conciliadas.max_row == 14
        assert pendencias.freeze_panes == "A2"
        assert conciliadas.freeze_panes == "A2"
        assert pendencias.auto_filter.ref == "A1:M8"
        assert conciliadas.auto_filter.ref == "A1:M14"

        cabecalho = [celula.value for celula in pendencias[1]]
        assert cabecalho == [celula.value for celula in conciliadas[1]]
        assert cabecalho[0] == "Status"
        assert cabecalho[4] == "Fornecedor"
        assert cabecalho[9] == "Diferença"

        viu_moeda = False
        viu_negativo = False
        for aba in (pendencias, conciliadas):
            for linha in aba.iter_rows(min_row=2, min_col=8, max_col=10):
                for celula in linha:
                    if celula.value is None:
                        continue
                    assert isinstance(celula.value, (int, float, Decimal))
                    assert not isinstance(celula.value, str)
                    assert "R$" in celula.number_format
                    viu_moeda = True
                    if celula.column == 10 and celula.value < 0:
                        viu_negativo = True
        assert viu_moeda
        assert viu_negativo

        vistos: set[str] = set()
        for linha in pendencias.iter_rows(min_row=2, max_col=1):
            status = linha[0].value
            assert status in _CORES_PENDENCIA
            assert _cor_rgb(linha[0]) == _CORES_PENDENCIA[status]
            vistos.add(str(status))
        assert vistos == set(_CORES_PENDENCIA)

        for aba in (pendencias, conciliadas, planilha["Resumo_Gerencial"]):
            for letra in aba.column_dimensions.values():
                if letra.width is None:
                    continue
                assert 12 <= letra.width <= 48
    finally:
        planilha.close()


def test_excel_formula_injection_prefixa_apostrofo(tmp_path: Path) -> None:
    payload = "=CMD|' /C calc'!A0"
    item = ItemConciliado(
        status=StatusConciliacao.DIVERGENCIA_VALOR,
        origem="XML_E_FINANCEIRO",
        motivo="Tentativa de fórmula na célula de fornecedor.",
        fornecedor=payload,
        numero_nf=9000,
        serie=1,
        valor_xml=Decimal("10.00"),
        valor_financeiro=Decimal("15.00"),
        diferenca_valor=Decimal("-5.00"),
    )
    resumo = ResumoLote.criar(lote="injecao", itens=[item])
    caminho = ExcelReporter().gerar(resumo, tmp_path)

    planilha = load_workbook(caminho)
    try:
        fornecedor = planilha["Pendencias"]["E2"].value
        assert isinstance(fornecedor, str)
        assert fornecedor.startswith("'")
        assert fornecedor == "'" + payload

        diferenca = planilha["Pendencias"]["J2"].value
        assert isinstance(diferenca, (int, float, Decimal))
        assert not isinstance(diferenca, str)
        assert diferenca < 0
        assert "R$" in planilha["Pendencias"]["J2"].number_format
    finally:
        planilha.close()


def test_html_amostra_contem_totais_e_moeda_br(tmp_path: Path) -> None:
    resumo = _resumo_amostra()
    caminho = HtmlReporter().gerar(resumo, tmp_path)
    html = caminho.read_text(encoding="utf-8")

    assert caminho.exists()
    assert caminho.parent.resolve() == tmp_path.resolve()
    assert _NOME_HTML.fullmatch(caminho.name)
    assert "BateNota" in html
    assert "Total Itens" in html
    assert str(resumo.total_itens) in html
    assert str(resumo.total_conciliadas) in html
    assert "Pendências (Ação Necessária)" in html
    assert formatar_money_br(resumo.valor_total_xml) in html
    assert formatar_money_br(resumo.valor_total_financeiro) in html
    assert formatar_money_br(resumo.valor_total_conciliado) in html
    assert "-R$ 5,00" in html
    assert "-R$ 0,03" in html
    assert "@media print" in html


def test_html_escapa_xss_no_fornecedor(tmp_path: Path) -> None:
    item = ItemConciliado(
        status=StatusConciliacao.SEM_CORRESPONDENCIA,
        origem="APENAS_XML",
        motivo="Fornecedor com marcação perigosa.",
        fornecedor="<script>alert('xss')</script>",
        arquivo_xml="nfe_xss.xml",
    )
    resumo = ResumoLote.criar(lote="xss-lote", itens=[item])
    caminho = HtmlReporter().gerar(resumo, tmp_path)
    html = caminho.read_text(encoding="utf-8")

    assert "&lt;script&gt;" in html
    assert "<script>" not in html
    assert "<script>" not in html.lower()


def test_lote_malicioso_fica_dentro_do_tmp_path(tmp_path: Path) -> None:
    resumo = _resumo_amostra("../../evil/lote")
    excel = ExcelReporter().gerar(resumo, tmp_path)
    html = HtmlReporter().gerar(resumo, tmp_path)
    base = tmp_path.resolve()

    for caminho in (excel, html):
        resolvido = caminho.resolve()
        assert resolvido.is_relative_to(base)
        assert resolvido.parent == base
        assert ".." not in caminho.name
        assert "/" not in caminho.name
        assert "\\" not in caminho.name

    assert _NOME_EXCEL.fullmatch(excel.name)
    assert _NOME_HTML.fullmatch(html.name)
    assert "evil_lote" in excel.name
    assert "evil_lote" in html.name
