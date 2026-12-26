"""Resultado tipado de um lote de conciliação NF-e × financeiro.
Typed result models for an NF-e × financial reconciliation batch.

`ReconciliationStatus` fecha o conjunto de desfechos do cruzamento.
`ReconciliationStatus` closes the set of matching outcomes.
`ReconciledItem` guarda um par (ou a ausência dele) sem dados pessoais além
do mínimo operacional. `BatchSummary` agrega contadores, totais e o payload
enxuto enviado ao n8n.
`ReconciledItem` stores a match (or absence thereof) keeping only minimal
operational data. `BatchSummary` aggregates counters, totals, and the compact
payload sent to n8n.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .nfe import normalize_date, normalize_money

# Origem do item no cruzamento. Não é status: um XML inválido e uma nota
# sem par no financeiro são falhas diferentes e precisam de rastreio distinto.
# Origin of the item in matching. Distinct from status: an invalid XML and an
# unmatched invoice represent different failures and require separate tracking.
ReconciliationOrigin = Literal[
    "XML_E_FINANCEIRO",
    "APENAS_XML",
    "APENAS_FINANCEIRO",
    "XML_INVALIDO",
]

_ZERO = Decimal("0.00")


def _format_decimal(value: Decimal) -> str:
    """Serializa centavos como texto, sem notação científica.
    Serializes cents as text without scientific notation.
    """
    return format(value, "f")


def _format_optional_decimal(value: Decimal | None) -> str | None:
    if value is None:
        return None
    return _format_decimal(value)


def _blank_to_none(value: Any) -> Any:
    """Converte texto em branco em None; demais tipos seguem para o Pydantic.
    Converts blank strings to None; other types pass through to Pydantic.
    """
    if isinstance(value, str):
        text = value.strip()
        return text or None
    return value


class ReconciliationStatus(str, Enum):
    """Desfecho fechado de um item do lote. Não adicionar valores fora desta lista.
    Closed set of outcomes for a batch item. Do not add values outside this list.
    """

    CONCILIADA = "CONCILIADA"
    DIVERGENCIA_VALOR = "DIVERGENCIA_VALOR"
    DUPLICADA_OU_INVALIDA = "DUPLICADA_OU_INVALIDA"
    SEM_CORRESPONDENCIA = "SEM_CORRESPONDENCIA"


class ReconciledItem(BaseModel):
    """Um resultado de cruzamento, com rastreio opcional e valores em Decimal.
    A single reconciliation outcome with optional tracing and Decimal amounts.
    """

    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)

    status: ReconciliationStatus
    origin: ReconciliationOrigin
    reason: str = Field(..., min_length=1, description="Explicação operacional / Operational reason")

    xml_file: str | None = None
    entry_id: str | None = None
    access_key: str | None = None
    invoice_number: int | None = None
    series: int | None = None
    issuer_cnpj: str | None = None
    supplier: str | None = None
    reference_date: date | None = None

    xml_amount: Decimal | None = None
    financial_amount: Decimal | None = None
    # Pode ser negativo: a diferença carrega o sinal (XML − financeiro).
    # May be negative: the difference carries the sign (XML − financial).
    amount_diff: Decimal | None = None

    @field_validator(
        "xml_file",
        "entry_id",
        "access_key",
        "issuer_cnpj",
        "supplier",
        mode="before",
    )
    @classmethod
    def _optional_texts(cls, value: Any) -> Any:
        return _blank_to_none(value)

    @field_validator("invoice_number", "series", mode="before")
    @classmethod
    def _optional_ints(cls, value: Any) -> Any:
        return _blank_to_none(value)

    @field_validator("reference_date", mode="before")
    @classmethod
    def _validate_reference_date(cls, value: Any) -> date | None:
        value = _blank_to_none(value)
        if value is None:
            return None
        return normalize_date(value)

    @field_validator("xml_amount", "financial_amount", mode="before")
    @classmethod
    def _validate_amounts(cls, value: Any) -> Decimal | None:
        value = _blank_to_none(value)
        if value is None:
            return None
        return normalize_money(value, allow_negative=False)

    @field_validator("amount_diff", mode="before")
    @classmethod
    def _validate_diff(cls, value: Any) -> Decimal | None:
        value = _blank_to_none(value)
        if value is None:
            return None
        return normalize_money(value, allow_negative=True)

    def to_minimal_alert(self) -> dict[str, Any]:
        """Dict operacional para alerta. Omite chave de acesso e CNPJ (LGPD).
        Operational alert dict. Omits access key and CNPJ (LGPD).
        """
        return {
            "status": self.status.value,
            "origem": self.origin,
            "numero_nf": self.invoice_number,
            "fornecedor": self.supplier,
            "arquivo_xml": self.xml_file,
            "id_lancamento": self.entry_id,
            "valor_xml": _format_optional_decimal(self.xml_amount),
            "valor_financeiro": _format_optional_decimal(self.financial_amount),
            "diferenca_valor": _format_optional_decimal(self.amount_diff),
            "motivo": self.reason,
        }


def _reconciled_reference_amount(item: ReconciledItem) -> Decimal:
    """Um único valor por item conciliado, para não somar XML e financeiro duas vezes.
    Single amount per matched item so XML and financial values are not double-counted.

    Prefere o valor do XML (documento fiscal). Se a nota conciliada só trouxer
    o lançamento, usa o valor financeiro. Itens sem valor contribuem com zero.
    Prefers the XML amount (tax document). Falls back to financial amount if absent.
    Items without an amount contribute zero.
    """
    if item.xml_amount is not None:
        return item.xml_amount
    if item.financial_amount is not None:
        return item.financial_amount
    return _ZERO


def _as_item(item: ReconciledItem | Mapping[str, Any]) -> ReconciledItem:
    if isinstance(item, ReconciledItem):
        return item
    if isinstance(item, Mapping):
        return ReconciledItem.model_validate(dict(item))
    raise TypeError(
        "Item de conciliação deve ser ReconciledItem ou dict compatível, "
        f"recebido {type(item).__name__}."
    )


class BatchSummary(BaseModel):
    """Fotografia imutável de um lote: contadores, totais e a lista de itens.
    Immutable snapshot of a batch: counters, totals, and the list of items.
    """

    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)

    batch: str = Field(..., min_length=1)
    executed_at: datetime
    total_items: int = Field(..., ge=0)
    total_reconciled: int = Field(..., ge=0)
    total_amount_mismatch: int = Field(..., ge=0)
    total_duplicate_or_invalid: int = Field(..., ge=0)
    total_unmatched: int = Field(..., ge=0)
    total_xml_amount: Decimal
    total_financial_amount: Decimal
    total_reconciled_amount: Decimal
    items: list[ReconciledItem]
    excel_path: str | None = None
    html_path: str | None = None

    @field_validator("excel_path", "html_path", mode="before")
    @classmethod
    def _optional_paths(cls, value: Any) -> Any:
        return _blank_to_none(value)

    @field_validator("items", mode="before")
    @classmethod
    def _copy_items(cls, value: Any) -> Any:
        # Cópia rasa: quem chamou não altera o resumo ao mexer na lista original.
        # Shallow copy: callers cannot mutate the summary by modifying their list.
        if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
            return list(value)
        return value

    @field_validator(
        "total_xml_amount",
        "total_financial_amount",
        "total_reconciled_amount",
        mode="before",
    )
    @classmethod
    def _validate_monetary_totals(cls, value: Any) -> Decimal:
        return normalize_money(value, allow_negative=False)

    @model_validator(mode="after")
    def _check_counters(self) -> Self:
        """Exige soma dos 4 status == total_items == len(items), e cada contador fiel à lista.
        Enforces sum of the 4 statuses == total_items == len(items), matching the item list.
        """
        status_sum = (
            self.total_reconciled
            + self.total_amount_mismatch
            + self.total_duplicate_or_invalid
            + self.total_unmatched
        )
        count = len(self.items)
        if not (status_sum == self.total_items == count):
            raise ValueError(
                "Resumo de lote inconsistente: a soma dos status "
                f"({status_sum}) deve ser igual a total_items ({self.total_items}) "
                f"e ao número de itens ({count})."
            )

        observed = {status: 0 for status in ReconciliationStatus}
        for item in self.items:
            observed[item.status] += 1

        declared = {
            ReconciliationStatus.CONCILIADA: self.total_reconciled,
            ReconciliationStatus.DIVERGENCIA_VALOR: self.total_amount_mismatch,
            ReconciliationStatus.DUPLICADA_OU_INVALIDA: self.total_duplicate_or_invalid,
            ReconciliationStatus.SEM_CORRESPONDENCIA: self.total_unmatched,
        }
        if observed != declared:
            def _fmt(mapping: dict[ReconciliationStatus, int]) -> str:
                return ", ".join(f"{status.value}={qty}" for status, qty in mapping.items())

            raise ValueError(
                "Contadores do resumo não batem com os status dos itens: "
                f"declarado [{_fmt(declared)}]; observado [{_fmt(observed)}]."
            )
        return self

    @classmethod
    def create(
        cls,
        batch: str,
        items: Sequence[ReconciledItem | Mapping[str, Any]],
        *,
        executed_at: datetime | None = None,
        excel_path: str | None = None,
        html_path: str | None = None,
    ) -> BatchSummary:
        """Monta o resumo calculando contadores e totais a partir dos itens.
        Builds the summary by computing counters and totals from the items.

        `executed_at` ausente vira o instante atual em UTC.
        Missing `executed_at` defaults to the current UTC timestamp.
        `total_reconciled_amount` soma um valor por item CONCILIADA (XML, senão financeiro).
        `total_reconciled_amount` sums one amount per CONCILIADA item (XML, else financial).
        """
        when = executed_at if executed_at is not None else datetime.now(timezone.utc)
        typed_items = [_as_item(item) for item in items]

        totals = {status: 0 for status in ReconciliationStatus}
        total_xml_amount = _ZERO
        total_financial_amount = _ZERO
        total_reconciled_amount = _ZERO

        for item in typed_items:
            totals[item.status] += 1
            if item.xml_amount is not None:
                total_xml_amount += item.xml_amount
            if item.financial_amount is not None:
                total_financial_amount += item.financial_amount
            if item.status == ReconciliationStatus.CONCILIADA:
                total_reconciled_amount += _reconciled_reference_amount(item)

        return cls(
            batch=batch,
            executed_at=when,
            total_items=len(typed_items),
            total_reconciled=totals[ReconciliationStatus.CONCILIADA],
            total_amount_mismatch=totals[ReconciliationStatus.DIVERGENCIA_VALOR],
            total_duplicate_or_invalid=totals[ReconciliationStatus.DUPLICADA_OU_INVALIDA],
            total_unmatched=totals[ReconciliationStatus.SEM_CORRESPONDENCIA],
            total_xml_amount=total_xml_amount,
            total_financial_amount=total_financial_amount,
            total_reconciled_amount=total_reconciled_amount,
            items=typed_items,
            excel_path=excel_path,
            html_path=html_path,
        )

    @property
    def pending_items(self) -> list[ReconciledItem]:
        """Itens que não fecharam como conciliados.
        Items that did not close as reconciled.
        """
        return [item for item in self.items if item.status != ReconciliationStatus.CONCILIADA]

    def to_n8n_payload(self) -> dict[str, Any]:
        """JSON enxuto para o n8n: lote, KPIs, arquivos e pendências sem dados pessoais extras.
        Compact JSON for n8n: batch, KPIs, generated files, and pending alerts without PII.
        """
        return {
            "lote": self.batch,
            "executado_em": self.executed_at.isoformat(),
            "kpis": {
                "total_itens": self.total_items,
                "total_conciliadas": self.total_reconciled,
                "total_divergencia_valor": self.total_amount_mismatch,
                "total_duplicadas_ou_invalidas": self.total_duplicate_or_invalid,
                "total_sem_correspondencia": self.total_unmatched,
                "valor_total_xml": _format_decimal(self.total_xml_amount),
                "valor_total_financeiro": _format_decimal(self.total_financial_amount),
                "valor_total_conciliado": _format_decimal(self.total_reconciled_amount),
            },
            "arquivos_gerados": {
                "caminho_excel": self.excel_path,
                "caminho_html": self.html_path,
            },
            "pendencias": [item.to_minimal_alert() for item in self.pending_items],
        }
