"""Relatório de conciliação em HTML autocontido (CSS embutido, sem rede).
Self-contained HTML reconciliation report (inline CSS, no network calls).

O template passa por autoescape do Jinja2. Dinheiro é filtro de Decimal
no formato brasileiro: milhar com ponto, centavos com vírgula.
Templates use Jinja2 autoescape. Money is formatted from Decimal in BR format.
"""

from __future__ import annotations

import logging
import re
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from src.config import settings
from src.models.result import BatchSummary, ReconciliationStatus

logger = logging.getLogger(__name__)

_TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
_CENTS = Decimal("0.01")

# Mesma regra do Excel: só [A-Za-z0-9_-] no nome do arquivo.
# Same rule as Excel: allow only [A-Za-z0-9_-] in the filename.
_SAFE_BATCH_RE = re.compile(r"[^A-Za-z0-9_-]")

_STATUS_LABELS = {
    ReconciliationStatus.CONCILIADA.value: "Conciliada",
    ReconciliationStatus.DIVERGENCIA_VALOR.value: "Divergência de valor",
    ReconciliationStatus.DUPLICADA_OU_INVALIDA.value: "Duplicada / XML inválido",
    ReconciliationStatus.SEM_CORRESPONDENCIA.value: "Sem correspondência",
}

_ORIGIN_LABELS = {
    "XML_E_FINANCEIRO": "XML e financeiro",
    "APENAS_XML": "Apenas XML",
    "APENAS_FINANCEIRO": "Apenas financeiro",
    "XML_INVALIDO": "XML inválido",
}


def sanitize_batch_name(batch: str) -> str:
    """Reduz o lote a [A-Za-z0-9_-]. O resto vira '_' para não virar caminho.
    Sanitizes the batch name to [A-Za-z0-9_-], replacing other chars with '_'.
    """
    return _SAFE_BATCH_RE.sub("_", batch)


def format_money_br(value: Decimal | None) -> str:
    """Decimal brasileiro. 1250.40 → 'R$ 1.250,40'; negativo → '-R$ 5,00'; None → '-'.
    Brazilian Decimal format. 1250.40 → 'R$ 1.250,40'; negative → '-R$ 5,00'; None → '-'.
    """
    if value is None:
        return "-"
    if isinstance(value, float) or not isinstance(value, Decimal):
        raise TypeError(
            "Filtro monetário aceita Decimal ou None, "
            f"recebido {type(value).__name__}."
        )
    if not value.is_finite():
        raise ValueError(f"Valor monetário não é finito: '{value}'.")

    # __format__ do Decimal não passa por float. O agrupamento BR é feito à mão.
    # Decimal formatting avoids float; BR thousands grouping is done explicitly.
    quantized = value.quantize(_CENTS, rounding=ROUND_HALF_UP)
    sign = "-" if quantized < 0 else ""
    integer_part, _, cents = f"{abs(quantized):.2f}".partition(".")
    groups: list[str] = []
    while integer_part:
        groups.append(integer_part[-3:])
        integer_part = integer_part[:-3]
    text = ".".join(reversed(groups)) + "," + cents
    return f"{sign}R$ {text}"


def format_date_br(value: date | datetime | None) -> str:
    """Data de calendário em DD/MM/YYYY. Ausente vira travessão.
    Calendar date formatted as DD/MM/YYYY. Missing values render as an em dash.
    """
    if value is None:
        return "—"
    if isinstance(value, datetime):
        value = value.date()
    if not isinstance(value, date):
        raise TypeError(
            f"Data inválida para o relatório: {type(value).__name__}."
        )
    return value.strftime("%d/%m/%Y")


def _local_datetime(when: datetime) -> str:
    """DD/MM/YYYY HH:MM:SS no fuso local quando o instante traz fuso.
    DD/MM/YYYY HH:MM:SS in local timezone when the datetime is timezone-aware.
    """
    if when.tzinfo is not None and when.tzinfo.utcoffset(when) is not None:
        when = when.astimezone()
    return when.strftime("%d/%m/%Y %H:%M:%S")


def _prepare_path(batch: str, output_dir: Path | None) -> Path:
    """Monta o .html dentro de output_dir (padrão: settings.data_output_dir).
    Builds the .html path inside output_dir (default: settings.data_output_dir).
    """
    target = settings.data_output_dir if output_dir is None else Path(output_dir)
    target.mkdir(parents=True, exist_ok=True)
    base = target.resolve()
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"batenota_{sanitize_batch_name(batch)}_{stamp}.html"
    if filename != Path(filename).name:
        raise ValueError("Nome de arquivo de relatório inválido.")
    path = (base / filename).resolve()
    if not path.is_relative_to(base):
        raise ValueError(
            "Caminho de saída rejeitado: o arquivo ficaria fora do diretório permitido."
        )
    return path


def _build_env() -> Environment:
    """Autoescape ligado para html/xml. Sem isso o fornecedor vira HTML cru.
    Enables autoescape for html/xml to prevent raw HTML/XSS injection.
    """
    return Environment(
        loader=FileSystemLoader(_TEMPLATES_DIR),
        autoescape=select_autoescape(["html", "xml"]),
        trim_blocks=True,
        lstrip_blocks=True,
    )


class HtmlReporter:
    """Gera o HTML local do lote e devolve o caminho do arquivo.
    Generates the local HTML report for the batch and returns its file path.
    """

    def generate(self, summary: BatchSummary, output_dir: Path | None = None) -> Path:
        path = _prepare_path(summary.batch, output_dir)
        env = _build_env()
        env.filters["money"] = format_money_br
        env.filters["data_br"] = format_date_br
        template = env.get_template("report.html")
        total_pending = (
            summary.total_amount_mismatch
            + summary.total_duplicate_or_invalid
            + summary.total_unmatched
        )
        html = template.render(
            summary=summary,
            pending_items=summary.pending_items,
            reconciled_items=[
                item
                for item in summary.items
                if item.status == ReconciliationStatus.CONCILIADA
            ],
            executed_at=_local_datetime(summary.executed_at),
            total_pending=total_pending,
            status_labels=_STATUS_LABELS,
            origin_labels=_ORIGIN_LABELS,
        )
        path.write_text(html, encoding="utf-8")
        logger.info(
            "Relatório HTML gerado: %s | lote=%s | itens=%d | pendencias=%d | conciliadas=%d",
            path,
            summary.batch,
            summary.total_items,
            total_pending,
            summary.total_reconciled,
        )
        return path
