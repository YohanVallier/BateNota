"""Relatório gerencial de conciliação em planilha Excel (.xlsx).

Três abas fixas: Resumo_Gerencial, Pendencias e Conciliadas.
O nome do arquivo só aceita caracteres seguros (anti path traversal).
Texto que o Excel abriria como fórmula ganha um apóstrofo na frente.
Valor monetário entra como Decimal, nunca como float nem como texto.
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
from src.models.resultado import ItemConciliado, ResumoLote, StatusConciliacao

logger = logging.getLogger(__name__)

# Fora desta classe vira "_": bloqueia "..", barras e separadores no nome do arquivo.
_LOTE_SEGURO = re.compile(r"[^A-Za-z0-9_-]")
# Prefixo que o Excel trata como fórmula (CSV/formula injection).
_PREFIXOS_FORMULA = frozenset("=+-@\t\r")

_FORMATO_MOEDA = 'R$ #,##0.00;-R$ #,##0.00'
_FORMATO_DATA = "DD/MM/YYYY"
_LARGURA_MIN = 12
_LARGURA_MAX = 48

_NAVY = "0F172A"
_INDIGO = "4F46E5"
_BRANCO = "FFFFFF"
_CINZA = "475569"
_LINHA = "E2E8F0"

# Cores de fundo por status de pendência (âmbar, coral, índigo em tom claro).
_CORES_PENDENCIA: dict[StatusConciliacao, str] = {
    StatusConciliacao.DIVERGENCIA_VALOR: "FEF3C7",
    StatusConciliacao.DUPLICADA_OU_INVALIDA: "FEE2E2",
    StatusConciliacao.SEM_CORRESPONDENCIA: "E0E7FF",
}

TipoColuna = Literal["texto", "inteiro", "data", "moeda"]

_COLUNAS: tuple[tuple[str, TipoColuna], ...] = (
    ("Status", "texto"),
    ("Origem", "texto"),
    ("Nº NF", "inteiro"),
    ("Série", "inteiro"),
    ("Fornecedor", "texto"),
    ("CNPJ Emitente", "texto"),
    ("Data Ref.", "data"),
    ("Valor XML", "moeda"),
    ("Valor Financeiro", "moeda"),
    ("Diferença", "moeda"),
    ("Arquivo XML", "texto"),
    ("ID Lançamento", "texto"),
    ("Motivo", "texto"),
)

_FONTE = "Calibri"
_BORDA = Border(
    left=Side(style="thin", color=_LINHA),
    right=Side(style="thin", color=_LINHA),
    top=Side(style="thin", color=_LINHA),
    bottom=Side(style="thin", color=_LINHA),
)


def sanitizar_nome_lote(lote: str) -> str:
    """Reduz o lote a [A-Za-z0-9_-]. O resto vira '_' para não virar caminho."""
    return _LOTE_SEGURO.sub("_", lote)


def _data_hora_local(quando: datetime) -> str:
    """DD/MM/YYYY HH:MM:SS no fuso local quando o instante traz fuso."""
    if quando.tzinfo is not None and quando.tzinfo.utcoffset(quando) is not None:
        quando = quando.astimezone()
    return quando.strftime("%d/%m/%Y %H:%M:%S")


def _texto_excel(valor: str | None) -> str | None:
    """Apóstrofo à esquerda impede o Excel de executar o texto como fórmula."""
    if valor is None:
        return None
    if valor[:1] in _PREFIXOS_FORMULA:
        return "'" + valor
    return valor


def _exigir_decimal(valor: object) -> Decimal | None:
    """Recusa float: centavos em binário corrompem o valor da planilha."""
    if valor is None:
        return None
    if isinstance(valor, float) or not isinstance(valor, Decimal):
        raise TypeError(
            "Valor monetário deve ser Decimal ou None, "
            f"recebido {type(valor).__name__}."
        )
    if not valor.is_finite():
        raise ValueError(f"Valor monetário não é finito: '{valor}'.")
    return valor


def _preparar_caminho(lote: str, output_dir: Path | None, extensao: str) -> Path:
    """Monta o arquivo dentro de output_dir (padrão: settings.data_output_dir)."""
    destino = settings.data_output_dir if output_dir is None else Path(output_dir)
    destino.mkdir(parents=True, exist_ok=True)
    base = destino.resolve()
    carimbo = datetime.now().strftime("%Y%m%d_%H%M%S")
    nome = f"batenota_{sanitizar_nome_lote(lote)}_{carimbo}.{extensao}"
    if nome != Path(nome).name:
        raise ValueError("Nome de arquivo de relatório inválido.")
    caminho = (base / nome).resolve()
    if not caminho.is_relative_to(base):
        raise ValueError(
            "Caminho de saída rejeitado: o arquivo ficaria fora do diretório permitido."
        )
    return caminho


def _texto_largura(valor: object) -> str:
    if valor is None:
        return ""
    if isinstance(valor, datetime):
        return valor.strftime("%d/%m/%Y %H:%M:%S")
    if isinstance(valor, date):
        return valor.strftime("%d/%m/%Y")
    if isinstance(valor, Decimal):
        return f"{valor:,.2f}"
    return str(valor)


def _ajustar_colunas(aba: Worksheet) -> None:
    """Largura pelo conteúdo, presa entre o mínimo e o máximo."""
    for indice, coluna in enumerate(aba.columns, start=1):
        maior = 0
        for celula in coluna:
            tamanho = len(_texto_largura(celula.value))
            if tamanho > maior:
                maior = tamanho
        largura = min(max(maior + 2, _LARGURA_MIN), _LARGURA_MAX)
        aba.column_dimensions[get_column_letter(indice)].width = largura


def _valor_coluna(item: ItemConciliado, titulo: str) -> object:
    if titulo == "Status":
        return item.status.value
    if titulo == "Origem":
        return item.origem
    if titulo == "Nº NF":
        return item.numero_nf
    if titulo == "Série":
        return item.serie
    if titulo == "Fornecedor":
        return item.fornecedor
    if titulo == "CNPJ Emitente":
        return item.cnpj_emitente
    if titulo == "Data Ref.":
        return item.data_referencia
    if titulo == "Valor XML":
        return item.valor_xml
    if titulo == "Valor Financeiro":
        return item.valor_financeiro
    if titulo == "Diferença":
        return item.diferenca_valor
    if titulo == "Arquivo XML":
        return item.arquivo_xml
    if titulo == "ID Lançamento":
        return item.id_lancamento
    if titulo == "Motivo":
        return item.motivo
    raise ValueError(f"Coluna desconhecida: {titulo}.")


def _escrever_celula(celula: Cell, tipo: TipoColuna, valor: object) -> None:
    """Grava um campo. Inteiro e Decimal não passam pela sanitização de texto."""
    if tipo == "texto":
        if valor is not None and not isinstance(valor, str):
            raise TypeError(
                f"Coluna de texto recebeu {type(valor).__name__}."
            )
        celula.value = _texto_excel(valor)
        celula.alignment = Alignment(vertical="center", wrap_text=(celula.column == 13))
        return

    if tipo == "inteiro":
        if valor is None:
            celula.value = None
            return
        if isinstance(valor, bool) or not isinstance(valor, int):
            raise TypeError(
                f"Coluna inteira recebeu {type(valor).__name__}."
            )
        celula.value = valor
        celula.alignment = Alignment(horizontal="right", vertical="center")
        return

    if tipo == "moeda":
        celula.value = _exigir_decimal(valor)
        celula.number_format = _FORMATO_MOEDA
        celula.alignment = Alignment(horizontal="right", vertical="center")
        return

    if tipo == "data":
        if valor is not None and not isinstance(valor, date):
            raise TypeError(
                f"Coluna de data recebeu {type(valor).__name__}."
            )
        # date entra como data nativa; datetime.date não é texto com hífen.
        celula.value = valor
        if valor is not None:
            celula.number_format = _FORMATO_DATA
        celula.alignment = Alignment(horizontal="center", vertical="center")
        return

    raise ValueError(f"Tipo de coluna desconhecido: {tipo}.")


def _preencher_resumo(aba: Worksheet, resumo: ResumoLote) -> None:
    aba.sheet_properties.tabColor = _NAVY
    aba.sheet_view.showGridLines = False
    aba.merge_cells("A1:B1")
    titulo = aba["A1"]
    titulo.value = "BateNota — Relatório de Conciliação de NF-e"
    titulo.font = Font(name=_FONTE, size=16, bold=True, color=_BRANCO)
    titulo.fill = PatternFill("solid", fgColor=_NAVY)
    titulo.alignment = Alignment(horizontal="left", vertical="center")
    aba["B1"].fill = PatternFill("solid", fgColor=_NAVY)
    aba.row_dimensions[1].height = 30

    rotulo = Font(name=_FONTE, bold=True, color=_NAVY)
    aba["A2"] = "Lote"
    aba["A2"].font = rotulo
    aba["B2"] = _texto_excel(resumo.lote)
    aba["A3"] = "Data/Hora"
    aba["A3"].font = rotulo
    aba["B3"] = _data_hora_local(resumo.executado_em)

    cabecalho = Font(name=_FONTE, bold=True, color=_BRANCO)
    fundo_cabecalho = PatternFill("solid", fgColor=_INDIGO)
    aba["A5"] = "Indicador"
    aba["B5"] = "Valor"
    for coluna in ("A5", "B5"):
        aba[coluna].font = cabecalho
        aba[coluna].fill = fundo_cabecalho

    pendencias = (
        resumo.total_divergencia_valor
        + resumo.total_duplicadas_ou_invalidas
        + resumo.total_sem_correspondencia
    )
    indicadores: tuple[tuple[str, object, TipoColuna], ...] = (
        ("Total Itens", resumo.total_itens, "inteiro"),
        ("Conciliadas", resumo.total_conciliadas, "inteiro"),
        ("Pendências (total)", pendencias, "inteiro"),
        ("Divergência Valor", resumo.total_divergencia_valor, "inteiro"),
        ("Duplicadas/XML Inválido", resumo.total_duplicadas_ou_invalidas, "inteiro"),
        ("Sem Correspondência", resumo.total_sem_correspondencia, "inteiro"),
        ("Valor Total XML", resumo.valor_total_xml, "moeda"),
        ("Valor Total Financeiro", resumo.valor_total_financeiro, "moeda"),
        ("Valor Total Conciliado", resumo.valor_total_conciliado, "moeda"),
    )
    fonte_nome = Font(name=_FONTE, color=_NAVY)
    fonte_valor = Font(name=_FONTE, bold=True, color=_NAVY)
    for deslocamento, (nome, valor, tipo) in enumerate(indicadores):
        linha = 6 + deslocamento
        nome_celula = aba.cell(linha, 1, nome)
        nome_celula.font = fonte_nome
        nome_celula.border = _BORDA
        valor_celula = aba.cell(linha, 2)
        _escrever_celula(valor_celula, tipo, valor)
        valor_celula.font = fonte_valor
        valor_celula.border = _BORDA

    aba.merge_cells("A16:B16")
    nota = aba["A16"]
    nota.value = (
        "LGPD: uso interno. Relatório operacional sem chave de acesso. "
        "Não encaminhar fora da equipe responsável."
    )
    nota.font = Font(name=_FONTE, size=9, italic=True, color=_CINZA)
    nota.alignment = Alignment(wrap_text=True, vertical="center")
    aba.row_dimensions[16].height = 32
    _ajustar_colunas(aba)


def _preencher_itens(
    aba: Worksheet,
    itens: list[ItemConciliado],
    *,
    colorir_status: bool,
) -> None:
    fundo_cabecalho = PatternFill("solid", fgColor=_NAVY)
    fonte_cabecalho = Font(name=_FONTE, bold=True, color=_BRANCO)
    alinhamento_cabecalho = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for coluna, (titulo, _tipo) in enumerate(_COLUNAS, start=1):
        celula = aba.cell(1, coluna, titulo)
        celula.fill = fundo_cabecalho
        celula.font = fonte_cabecalho
        celula.alignment = alinhamento_cabecalho
        celula.border = _BORDA
    aba.row_dimensions[1].height = 22

    for indice, item in enumerate(itens, start=2):
        for coluna, (titulo, tipo) in enumerate(_COLUNAS, start=1):
            celula = aba.cell(indice, coluna)
            _escrever_celula(celula, tipo, _valor_coluna(item, titulo))
            celula.border = _BORDA
            celula.font = Font(name=_FONTE, color=_NAVY)
        if colorir_status:
            cor = _CORES_PENDENCIA.get(item.status)
            if cor is not None:
                preenchimento = PatternFill("solid", fgColor=cor)
                for coluna in range(1, len(_COLUNAS) + 1):
                    aba.cell(indice, coluna).fill = preenchimento

    aba.freeze_panes = "A2"
    ultima_linha = max(aba.max_row, 1)
    aba.auto_filter.ref = f"A1:{get_column_letter(len(_COLUNAS))}{ultima_linha}"
    aba.page_setup.orientation = "landscape"
    aba.page_setup.fitToWidth = 1
    aba.page_setup.fitToHeight = 0
    aba.page_setup.paperSize = aba.PAPERSIZE_A4
    aba.page_setup.horizontalCentered = True
    aba.sheet_properties.pageSetUpPr.fitToPage = True
    aba.print_title_rows = "1:1"
    aba.oddFooter.center.text = "BateNota — uso interno"
    _ajustar_colunas(aba)


def _montar(planilha: Workbook, resumo: ResumoLote) -> None:
    resumo_aba = planilha.active
    resumo_aba.title = "Resumo_Gerencial"
    pendencias = planilha.create_sheet("Pendencias")
    conciliadas = planilha.create_sheet("Conciliadas")
    planilha.properties.title = "BateNota — Relatório de Conciliação de NF-e"
    planilha.properties.creator = "BateNota"

    _preencher_resumo(resumo_aba, resumo)
    _preencher_itens(pendencias, resumo.pendencias, colorir_status=True)
    _preencher_itens(
        conciliadas,
        [item for item in resumo.itens if item.status == StatusConciliacao.CONCILIADA],
        colorir_status=False,
    )
    pendencias.sheet_properties.tabColor = "D97706"
    conciliadas.sheet_properties.tabColor = "059669"


class ExcelReporter:
    """Gera a planilha local do lote e devolve o caminho do .xlsx."""

    def gerar(self, resumo: ResumoLote, output_dir: Path | None = None) -> Path:
        caminho = _preparar_caminho(resumo.lote, output_dir, "xlsx")
        planilha = Workbook()
        try:
            _montar(planilha, resumo)
            planilha.save(caminho)
        finally:
            planilha.close()
        logger.info(
            "Relatório Excel gerado: %s | lote=%s | itens=%d | pendencias=%d | conciliadas=%d",
            caminho,
            resumo.lote,
            resumo.total_itens,
            resumo.total_itens - resumo.total_conciliadas,
            resumo.total_conciliadas,
        )
        return caminho
