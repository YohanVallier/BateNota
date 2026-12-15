"""Relatório de conciliação em HTML autocontido (CSS embutido, sem rede).

O template passa por autoescape do Jinja2. Dinheiro é filtro de Decimal
no formato brasileiro: milhar com ponto, centavos com vírgula.
"""

from __future__ import annotations

import logging
import re
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from src.config import settings
from src.models.resultado import ResumoLote, StatusConciliacao

logger = logging.getLogger(__name__)

_PASTA_TEMPLATES = Path(__file__).resolve().parent / "templates"
_CENTAVOS = Decimal("0.01")

# Mesma regra do Excel: só [A-Za-z0-9_-] no nome do arquivo.
_LOTE_SEGURO = re.compile(r"[^A-Za-z0-9_-]")

_ROTULOS_STATUS = {
    StatusConciliacao.CONCILIADA.value: "Conciliada",
    StatusConciliacao.DIVERGENCIA_VALOR.value: "Divergência de valor",
    StatusConciliacao.DUPLICADA_OU_INVALIDA.value: "Duplicada / XML inválido",
    StatusConciliacao.SEM_CORRESPONDENCIA.value: "Sem correspondência",
}

_ROTULOS_ORIGEM = {
    "XML_E_FINANCEIRO": "XML e financeiro",
    "APENAS_XML": "Apenas XML",
    "APENAS_FINANCEIRO": "Apenas financeiro",
    "XML_INVALIDO": "XML inválido",
}


def sanitizar_nome_lote(lote: str) -> str:
    """Reduz o lote a [A-Za-z0-9_-]. O resto vira '_' para não virar caminho."""
    return _LOTE_SEGURO.sub("_", lote)


def formatar_money_br(valor: Decimal | None) -> str:
    """Decimal brasileiro. 1250.40 → 'R$ 1.250,40'; negativo → '-R$ 5,00'; None → '-'."""
    if valor is None:
        return "-"
    if isinstance(valor, float) or not isinstance(valor, Decimal):
        raise TypeError(
            "Filtro monetário aceita Decimal ou None, "
            f"recebido {type(valor).__name__}."
        )
    if not valor.is_finite():
        raise ValueError(f"Valor monetário não é finito: '{valor}'.")

    # __format__ do Decimal não passa por float. O agrupamento BR é feito à mão.
    quantizado = valor.quantize(_CENTAVOS, rounding=ROUND_HALF_UP)
    sinal = "-" if quantizado < 0 else ""
    inteiro, _, centavos = f"{abs(quantizado):.2f}".partition(".")
    grupos: list[str] = []
    while inteiro:
        grupos.append(inteiro[-3:])
        inteiro = inteiro[:-3]
    texto = ".".join(reversed(grupos)) + "," + centavos
    return f"{sinal}R$ {texto}"


def formatar_data_br(valor: date | datetime | None) -> str:
    """Data de calendário em DD/MM/YYYY. Ausente vira travessão."""
    if valor is None:
        return "—"
    if isinstance(valor, datetime):
        valor = valor.date()
    if not isinstance(valor, date):
        raise TypeError(
            f"Data inválida para o relatório: {type(valor).__name__}."
        )
    return valor.strftime("%d/%m/%Y")


def _data_hora_local(quando: datetime) -> str:
    """DD/MM/YYYY HH:MM:SS no fuso local quando o instante traz fuso."""
    if quando.tzinfo is not None and quando.tzinfo.utcoffset(quando) is not None:
        quando = quando.astimezone()
    return quando.strftime("%d/%m/%Y %H:%M:%S")


def _preparar_caminho(lote: str, output_dir: Path | None) -> Path:
    """Monta o .html dentro de output_dir (padrão: settings.data_output_dir)."""
    destino = settings.data_output_dir if output_dir is None else Path(output_dir)
    destino.mkdir(parents=True, exist_ok=True)
    base = destino.resolve()
    carimbo = datetime.now().strftime("%Y%m%d_%H%M%S")
    nome = f"batenota_{sanitizar_nome_lote(lote)}_{carimbo}.html"
    if nome != Path(nome).name:
        raise ValueError("Nome de arquivo de relatório inválido.")
    caminho = (base / nome).resolve()
    if not caminho.is_relative_to(base):
        raise ValueError(
            "Caminho de saída rejeitado: o arquivo ficaria fora do diretório permitido."
        )
    return caminho


def _ambiente() -> Environment:
    """Autoescape ligado para html/xml. Sem isso o fornecedor vira HTML cru."""
    return Environment(
        loader=FileSystemLoader(_PASTA_TEMPLATES),
        autoescape=select_autoescape(["html", "xml"]),
        trim_blocks=True,
        lstrip_blocks=True,
    )


class HtmlReporter:
    """Gera o HTML local do lote e devolve o caminho do arquivo."""

    def gerar(self, resumo: ResumoLote, output_dir: Path | None = None) -> Path:
        caminho = _preparar_caminho(resumo.lote, output_dir)
        ambiente = _ambiente()
        ambiente.filters["money"] = formatar_money_br
        ambiente.filters["data_br"] = formatar_data_br
        template = ambiente.get_template("relatorio.html")
        total_pendencias = (
            resumo.total_divergencia_valor
            + resumo.total_duplicadas_ou_invalidas
            + resumo.total_sem_correspondencia
        )
        html = template.render(
            resumo=resumo,
            pendencias=resumo.pendencias,
            conciliadas=[
                item
                for item in resumo.itens
                if item.status == StatusConciliacao.CONCILIADA
            ],
            executado_em=_data_hora_local(resumo.executado_em),
            total_pendencias=total_pendencias,
            rotulos_status=_ROTULOS_STATUS,
            rotulos_origem=_ROTULOS_ORIGEM,
        )
        caminho.write_text(html, encoding="utf-8")
        logger.info(
            "Relatório HTML gerado: %s | lote=%s | itens=%d | pendencias=%d | conciliadas=%d",
            caminho,
            resumo.lote,
            resumo.total_itens,
            total_pendencias,
            resumo.total_conciliadas,
        )
        return caminho
