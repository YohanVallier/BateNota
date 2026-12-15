"""Modelos tipados de entrada para documentos fiscais (NF-e modelo 55).

Contém:
- Funções auxiliares de normalização (CNPJ, chave de acesso, data e Decimal).
- `NotaFiscal`: contrato imutável de uma NF-e válida extraída do XML.
- `ErroLeituraXml`: registro estruturado para arquivos corrompidos ou inválidos,
  permitindo isolar falhas por arquivo sem derrubar o lote inteiro.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

DUAS_CASAS = Decimal("0.01")


def limpar_digitos(valor: Any) -> str:
    """Remove pontuações e espaços, mantendo apenas dígitos numéricos."""
    if valor is None:
        return ""
    return "".join(ch for ch in str(valor) if ch.isdigit())


def normalizar_cnpj(valor: Any, nome_campo: str = "CNPJ") -> str:
    """Normaliza e valida um CNPJ contendo exatamente 14 dígitos."""
    digitos = limpar_digitos(valor)
    if len(digitos) != 14:
        raise ValueError(
            f"{nome_campo} inválido: esperado 14 dígitos após limpeza, "
            f"recebido {len(digitos)} ('{valor}')."
        )
    return digitos


def normalizar_chave_acesso(
    valor: Any,
    *,
    obrigatoria: bool = True,
) -> str | None:
    """Normaliza e valida uma chave de acesso NF-e de 44 dígitos."""
    digitos = limpar_digitos(valor)
    if not digitos:
        if obrigatoria:
            raise ValueError("Chave de acesso NF-e obrigatória não informada.")
        return None
    if len(digitos) != 44:
        raise ValueError(
            f"Chave de acesso NF-e inválida: esperado 44 dígitos, "
            f"recebido {len(digitos)}."
        )
    return digitos


def normalizar_data(valor: Any) -> date:
    """Converte date, datetime, ISO-8601 (XML) ou DD/MM/AAAA (BR) em `date`."""
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    if isinstance(valor, str):
        texto = valor.strip()
        if not texto:
            raise ValueError("Data vazia não permitida.")
        # 1) Formato ISO-8601 (ex.: 2026-11-01 ou 2026-11-01T10:30:00-03:00)
        try:
            return datetime.fromisoformat(texto).date()
        except ValueError:
            pass
        # 2) Formato brasileiro comum em planilhas (ex.: 01/11/2026)
        for formato in ("%d/%m/%Y", "%d-%m-%Y"):
            try:
                return datetime.strptime(texto, formato).date()
            except ValueError:
                continue
    raise ValueError(f"Formato de data inválido: '{valor}'.")


def normalizar_valor_monetario(
    valor: Any,
    *,
    permitir_negativo: bool = False,
) -> Decimal:
    """Converte entrada monetária para `Decimal` exato com 2 casas decimais.

    Regra financeira do BateNota: bloqueia `float` cru para impedir erros de
    arredondamento binário (ex.: 0.1 + 0.2 != 0.3).
    """
    if isinstance(valor, bool):
        raise TypeError("Valor monetário não pode ser booleano.")
    if isinstance(valor, float):
        raise TypeError(
            "Valor monetário em float não é permitido. "
            "Envie como string ou Decimal para preservar precisão de centavos."
        )

    if isinstance(valor, Decimal):
        dec = valor
    elif isinstance(valor, int):
        dec = Decimal(valor)
    elif isinstance(valor, str):
        texto = valor.strip().replace("R$", "").replace(" ", "")
        if not texto:
            raise ValueError("Valor monetário vazio.")

        # Detecta formato brasileiro (1.250,40) vs. americano/XML (1250.40)
        if "," in texto and "." in texto:
            if texto.rfind(",") > texto.rfind("."):
                texto = texto.replace(".", "").replace(",", ".")
            else:
                texto = texto.replace(",", "")
        elif "," in texto:
            texto = texto.replace(",", ".")

        try:
            dec = Decimal(texto)
        except InvalidOperation as exc:
            raise ValueError(f"Valor monetário inválido: '{valor}'.") from exc
    else:
        raise TypeError(f"Tipo não suportado para valor monetário: {type(valor).__name__}.")

    if not dec.is_finite():
        raise ValueError(f"Valor monetário não finito: '{valor}'.")
    if not permitir_negativo and dec < Decimal("0.00"):
        raise ValueError(f"Valor monetário não pode ser negativo: '{valor}'.")

    return dec.quantize(DUAS_CASAS, rounding=ROUND_HALF_UP)


class NotaFiscal(BaseModel):
    """Representação tipada e validada de uma NF-e modelo 55."""

    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)

    chave_acesso: str = Field(..., description="Chave de acesso de 44 dígitos da NF-e")
    numero: int = Field(..., gt=0, description="Número da nota fiscal (<nNF>)")
    serie: int = Field(..., ge=0, description="Série da nota fiscal (<serie>)")
    data_emissao: date = Field(..., description="Data de emissão da nota (<dhEmi>)")
    emitente_cnpj: str = Field(..., description="CNPJ do emitente (14 dígitos)")
    emitente_nome: str = Field(..., min_length=1, description="Razão social do emitente")
    destinatario_cnpj: str = Field(..., description="CNPJ do destinatário (14 dígitos)")
    destinatario_nome: str = Field(..., min_length=1, description="Razão social do destinatário")
    valor_total: Decimal = Field(..., description="Valor total da NF-e (<vNF>) em Decimal")
    arquivo_origem: str = Field(..., min_length=1, description="Nome do arquivo XML lido")

    @field_validator("chave_acesso", mode="before")
    @classmethod
    def _validar_chave(cls, valor: Any) -> str:
        chave = normalizar_chave_acesso(valor, obrigatoria=True)
        assert chave is not None
        return chave

    @field_validator("emitente_cnpj", mode="before")
    @classmethod
    def _validar_emitente_cnpj(cls, valor: Any) -> str:
        return normalizar_cnpj(valor, nome_campo="CNPJ do emitente")

    @field_validator("destinatario_cnpj", mode="before")
    @classmethod
    def _validar_destinatario_cnpj(cls, valor: Any) -> str:
        return normalizar_cnpj(valor, nome_campo="CNPJ do destinatário")

    @field_validator("data_emissao", mode="before")
    @classmethod
    def _validar_data_emissao(cls, valor: Any) -> date:
        return normalizar_data(valor)

    @field_validator("valor_total", mode="before")
    @classmethod
    def _validar_valor_total(cls, valor: Any) -> Decimal:
        return normalizar_valor_monetario(valor, permitir_negativo=False)

    @property
    def chave_composta(self) -> tuple[str, int, int]:
        """Identificador alternativo (CNPJ, número, série) quando o CSV não traz chave."""
        return (self.emitente_cnpj, self.numero, self.serie)


class ErroLeituraXml(BaseModel):
    """Captura isolada de erro ao ler ou validar um arquivo XML do lote."""

    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)

    arquivo_origem: str = Field(..., min_length=1)
    motivo: str = Field(..., min_length=1)
    chave_acesso: str | None = Field(default=None)
