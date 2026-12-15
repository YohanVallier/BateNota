"""Lançamento financeiro tipado, alinhado às colunas de `financeiro.csv`.

Colunas de origem:
`id_lancamento`, `chave_nfe`, `numero_nf`, `serie`, `cnpj_emitente`,
`fornecedor`, `data_vencimento`, `valor_lancado`.

A normalização reutiliza as funções de `nfe.py` (CNPJ, chave, data e Decimal).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .nfe import (
    normalizar_chave_acesso,
    normalizar_cnpj,
    normalizar_data,
    normalizar_valor_monetario,
)


class LancamentoFinanceiro(BaseModel):
    """Uma linha do contas a pagar/receber usada na conciliação com a NF-e."""

    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)

    id_lancamento: str = Field(..., min_length=1, description="Identificador do lançamento no financeiro")
    chave_nfe: str | None = Field(
        default=None,
        description="Chave de acesso de 44 dígitos; vazio vira None",
    )
    numero_nf: int = Field(..., gt=0, description="Número da nota fiscal vinculada")
    serie: int = Field(default=1, ge=0, description="Série da nota; 1 quando o CSV omite")
    cnpj_emitente: str = Field(..., description="CNPJ do emitente com 14 dígitos")
    fornecedor: str = Field(..., min_length=1, description="Nome do fornecedor no financeiro")
    data_vencimento: date = Field(..., description="Data de vencimento do lançamento")
    valor_lancado: Decimal = Field(..., description="Valor lançado, com 2 casas decimais")

    @field_validator("chave_nfe", mode="before")
    @classmethod
    def _validar_chave_nfe(cls, valor: Any) -> str | None:
        # String vazia (célula em branco no CSV) não é chave: vira ausência.
        return normalizar_chave_acesso(valor, obrigatoria=False)

    @field_validator("numero_nf", mode="before")
    @classmethod
    def _limpar_numero_nf(cls, valor: Any) -> Any:
        if isinstance(valor, str):
            return valor.strip()
        return valor

    @field_validator("serie", mode="before")
    @classmethod
    def _serie_padrao(cls, valor: Any) -> Any:
        # Célula vazia no CSV equivale a omitir a série e cai no default 1.
        if valor is None:
            return 1
        if isinstance(valor, str):
            texto = valor.strip()
            return texto or 1
        return valor

    @field_validator("cnpj_emitente", mode="before")
    @classmethod
    def _validar_cnpj_emitente(cls, valor: Any) -> str:
        return normalizar_cnpj(valor, nome_campo="CNPJ do emitente")

    @field_validator("data_vencimento", mode="before")
    @classmethod
    def _validar_data_vencimento(cls, valor: Any) -> date:
        return normalizar_data(valor)

    @field_validator("valor_lancado", mode="before")
    @classmethod
    def _validar_valor_lancado(cls, valor: Any) -> Decimal:
        return normalizar_valor_monetario(valor, permitir_negativo=False)

    @property
    def chave_composta(self) -> tuple[str, int, int]:
        """Identificador (CNPJ, número, série) para cruzar com a NF-e sem a chave."""
        return (self.cnpj_emitente, self.numero_nf, self.serie)
