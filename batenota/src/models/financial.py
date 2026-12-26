"""Lançamento financeiro tipado, alinhado às colunas de `financial.csv`.
Typed financial entry aligned with the columns of `financial.csv`.

Colunas de origem / Source columns:
`id_lancamento`, `chave_nfe`, `numero_nf`, `serie`, `cnpj_emitente`,
`fornecedor`, `data_vencimento`, `valor_lancado`.

A normalização reutiliza as funções de `nfe.py` (CNPJ, chave, data e Decimal).
Normalization reuses the helper functions from `nfe.py` (CNPJ, key, date, Decimal).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .nfe import (
    normalize_access_key,
    normalize_cnpj,
    normalize_date,
    normalize_money,
)


class FinancialEntry(BaseModel):
    """Uma linha do contas a pagar/receber usada na conciliação com a NF-e.
    A payable/receivable ledger row used for reconciliation against the NF-e.
    """

    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)

    entry_id: str = Field(..., min_length=1, description="Identificador do lançamento / Entry ID")
    nfe_key: str | None = Field(
        default=None,
        description="Chave de acesso de 44 dígitos; vazio vira None / 44-digit access key; blank becomes None",
    )
    invoice_number: int = Field(..., gt=0, description="Número da nota fiscal vinculada / Linked invoice number")
    series: int = Field(default=1, ge=0, description="Série da nota; 1 quando omitida / Invoice series; 1 when omitted")
    issuer_cnpj: str = Field(..., description="CNPJ do emitente (14 dígitos) / Issuer CNPJ (14 digits)")
    supplier: str = Field(..., min_length=1, description="Nome do fornecedor / Supplier name")
    due_date: date = Field(..., description="Data de vencimento / Entry due date")
    entry_amount: Decimal = Field(..., description="Valor lançado (2 casas) / Entry amount (2 decimals)")

    @field_validator("nfe_key", mode="before")
    @classmethod
    def _validate_nfe_key(cls, value: Any) -> str | None:
        # String vazia (célula em branco no CSV) não é chave: vira ausência.
        # Empty string (blank cell in CSV) is not a key: treat as absent.
        return normalize_access_key(value, required=False)

    @field_validator("invoice_number", mode="before")
    @classmethod
    def _strip_invoice_number(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("series", mode="before")
    @classmethod
    def _default_series(cls, value: Any) -> Any:
        # Célula vazia no CSV equivale a omitir a série e cai no default 1.
        # Blank CSV cell equals omitting the series and defaults to 1.
        if value is None:
            return 1
        if isinstance(value, str):
            text = value.strip()
            return text or 1
        return value

    @field_validator("issuer_cnpj", mode="before")
    @classmethod
    def _validate_issuer_cnpj(cls, value: Any) -> str:
        return normalize_cnpj(value, field_name="CNPJ do emitente")

    @field_validator("due_date", mode="before")
    @classmethod
    def _validate_due_date(cls, value: Any) -> date:
        return normalize_date(value)

    @field_validator("entry_amount", mode="before")
    @classmethod
    def _validate_entry_amount(cls, value: Any) -> Decimal:
        return normalize_money(value, allow_negative=False)

    @property
    def composite_key(self) -> tuple[str, int, int]:
        """Identificador (CNPJ, número, série) para cruzar com a NF-e sem a chave.
        Alternative key (CNPJ, number, series) to match the NF-e without the access key.
        """
        return (self.issuer_cnpj, self.invoice_number, self.series)
