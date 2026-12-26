"""Modelos tipados de entrada para documentos fiscais (NF-e modelo 55).
Typed input models for Brazilian tax documents (NF-e model 55).

Contém / Contains:
- Funções auxiliares de normalização (CNPJ, chave de acesso, data e Decimal).
  Helper normalization functions (CNPJ, access key, date, and Decimal).
- `Invoice`: contrato imutável de uma NF-e válida extraída do XML.
  Immutable contract for a valid NF-e extracted from XML.
- `XmlReadError`: registro estruturado para arquivos corrompidos ou inválidos,
  permitindo isolar falhas por arquivo sem derrubar o lote inteiro.
  Structured record for corrupted or invalid files, isolating per-file errors
  without crashing the entire batch.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

TWO_DECIMALS = Decimal("0.01")


def strip_digits(value: Any) -> str:
    """Remove pontuações e espaços, mantendo apenas dígitos numéricos.
    Removes punctuation and spaces, keeping numeric digits only.
    """
    if value is None:
        return ""
    return "".join(ch for ch in str(value) if ch.isdigit())


def normalize_cnpj(value: Any, field_name: str = "CNPJ") -> str:
    """Normaliza e valida um CNPJ contendo exatamente 14 dígitos.
    Normalizes and validates a CNPJ containing exactly 14 digits.
    """
    digits = strip_digits(value)
    if len(digits) != 14:
        raise ValueError(
            f"{field_name} inválido: esperado 14 dígitos após limpeza, "
            f"recebido {len(digits)} ('{value}')."
        )
    return digits


def normalize_access_key(
    value: Any,
    *,
    required: bool = True,
) -> str | None:
    """Normaliza e valida uma chave de acesso NF-e de 44 dígitos.
    Normalizes and validates a 44-digit NF-e access key.
    """
    digits = strip_digits(value)
    if not digits:
        if required:
            raise ValueError("Chave de acesso NF-e obrigatória não informada.")
        return None
    if len(digits) != 44:
        raise ValueError(
            f"Chave de acesso NF-e inválida: esperado 44 dígitos, "
            f"recebido {len(digits)}."
        )
    return digits


def normalize_date(value: Any) -> date:
    """Converte date, datetime, ISO-8601 (XML) ou DD/MM/AAAA (BR) em `date`.
    Converts date, datetime, ISO-8601 (XML), or DD/MM/YYYY (BR) into `date`.
    """
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            raise ValueError("Data vazia não permitida.")
        # 1) Formato ISO-8601 (ex.: 2026-11-01 ou 2026-11-01T10:30:00-03:00)
        # 1) ISO-8601 format (e.g., 2026-11-01 or 2026-11-01T10:30:00-03:00)
        try:
            return datetime.fromisoformat(text).date()
        except ValueError:
            pass
        # 2) Formato brasileiro comum em planilhas (ex.: 01/11/2026)
        # 2) Brazilian format common in spreadsheets (e.g., 01/11/2026)
        for fmt in ("%d/%m/%Y", "%d-%m-%Y"):
            try:
                return datetime.strptime(text, fmt).date()
            except ValueError:
                continue
    raise ValueError(f"Formato de data inválido: '{value}'.")


def normalize_money(
    value: Any,
    *,
    allow_negative: bool = False,
) -> Decimal:
    """Converte entrada monetária para `Decimal` exato com 2 casas decimais.
    Converts a monetary input into an exact `Decimal` with 2 decimal places.

    Regra financeira do BateNota: bloqueia `float` cru para impedir erros de
    arredondamento binário (ex.: 0.1 + 0.2 != 0.3).
    BateNota financial rule: blocks raw `float` to prevent binary rounding
    errors (e.g., 0.1 + 0.2 != 0.3).
    """
    if isinstance(value, bool):
        raise TypeError("Valor monetário não pode ser booleano.")
    if isinstance(value, float):
        raise TypeError(
            "Valor monetário em float não é permitido. "
            "Envie como string ou Decimal para preservar precisão de centavos."
        )

    if isinstance(value, Decimal):
        dec = value
    elif isinstance(value, int):
        dec = Decimal(value)
    elif isinstance(value, str):
        text = value.strip().replace("R$", "").replace(" ", "")
        if not text:
            raise ValueError("Valor monetário vazio.")

        # Detecta formato brasileiro (1.250,40) vs. americano/XML (1250.40)
        # Detects Brazilian format (1.250,40) vs. US/XML format (1250.40)
        if "," in text and "." in text:
            if text.rfind(",") > text.rfind("."):
                text = text.replace(".", "").replace(",", ".")
            else:
                text = text.replace(",", "")
        elif "," in text:
            text = text.replace(",", ".")

        try:
            dec = Decimal(text)
        except InvalidOperation as exc:
            raise ValueError(f"Valor monetário inválido: '{value}'.") from exc
    else:
        raise TypeError(f"Tipo não suportado para valor monetário: {type(value).__name__}.")

    if not dec.is_finite():
        raise ValueError(f"Valor monetário não finito: '{value}'.")
    if not allow_negative and dec < Decimal("0.00"):
        raise ValueError(f"Valor monetário não pode ser negativo: '{value}'.")

    return dec.quantize(TWO_DECIMALS, rounding=ROUND_HALF_UP)


class Invoice(BaseModel):
    """Representação tipada e validada de uma NF-e modelo 55.
    Typed and validated representation of an NF-e model 55 invoice.
    """

    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)

    access_key: str = Field(..., description="Chave de acesso de 44 dígitos da NF-e / 44-digit NF-e access key")
    number: int = Field(..., gt=0, description="Número da nota fiscal (<nNF>) / Invoice number (<nNF>)")
    series: int = Field(..., ge=0, description="Série da nota fiscal (<serie>) / Invoice series (<serie>)")
    issue_date: date = Field(..., description="Data de emissão (<dhEmi>) / Issue date (<dhEmi>)")
    issuer_cnpj: str = Field(..., description="CNPJ do emitente (14 dígitos) / Issuer CNPJ (14 digits)")
    issuer_name: str = Field(..., min_length=1, description="Razão social do emitente / Issuer legal name")
    recipient_cnpj: str = Field(..., description="CNPJ do destinatário (14 dígitos) / Recipient CNPJ (14 digits)")
    recipient_name: str = Field(..., min_length=1, description="Razão social do destinatário / Recipient legal name")
    total_amount: Decimal = Field(..., description="Valor total (<vNF>) em Decimal / Total amount (<vNF>) as Decimal")
    source_file: str = Field(..., min_length=1, description="Nome do arquivo XML lido / Parsed XML filename")

    @field_validator("access_key", mode="before")
    @classmethod
    def _validate_access_key(cls, value: Any) -> str:
        key = normalize_access_key(value, required=True)
        assert key is not None
        return key

    @field_validator("issuer_cnpj", mode="before")
    @classmethod
    def _validate_issuer_cnpj(cls, value: Any) -> str:
        return normalize_cnpj(value, field_name="CNPJ do emitente")

    @field_validator("recipient_cnpj", mode="before")
    @classmethod
    def _validate_recipient_cnpj(cls, value: Any) -> str:
        return normalize_cnpj(value, field_name="CNPJ do destinatário")

    @field_validator("issue_date", mode="before")
    @classmethod
    def _validate_issue_date(cls, value: Any) -> date:
        return normalize_date(value)

    @field_validator("total_amount", mode="before")
    @classmethod
    def _validate_total_amount(cls, value: Any) -> Decimal:
        return normalize_money(value, allow_negative=False)

    @property
    def composite_key(self) -> tuple[str, int, int]:
        """Identificador alternativo (CNPJ, número, série) quando o CSV não traz chave.
        Alternative key (CNPJ, number, series) when the CSV omits the access key.
        """
        return (self.issuer_cnpj, self.number, self.series)


class XmlReadError(BaseModel):
    """Captura isolada de erro ao ler ou validar um arquivo XML do lote.
    Isolated error record when reading or validating a batch XML file.
    """

    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)

    source_file: str = Field(..., min_length=1)
    reason: str = Field(..., min_length=1)
    access_key: str | None = Field(default=None)
