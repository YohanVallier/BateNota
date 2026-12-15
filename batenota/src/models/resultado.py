"""Resultado tipado de um lote de conciliação NF-e × financeiro.

`StatusConciliacao` fecha o conjunto de desfechos do cruzamento.
`ItemConciliado` guarda um par (ou a ausência dele) sem dados pessoais além
do mínimo operacional. `ResumoLote` agrega contadores, totais e o payload
enxuto enviado ao n8n.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .nfe import normalizar_data, normalizar_valor_monetario

# Origem do item no cruzamento. Não é status: um XML inválido e uma nota
# sem par no financeiro são falhas diferentes e precisam de rastreio distinto.
OrigemConciliacao = Literal[
    "XML_E_FINANCEIRO",
    "APENAS_XML",
    "APENAS_FINANCEIRO",
    "XML_INVALIDO",
]

_ZERO = Decimal("0.00")


def _formatar_decimal(valor: Decimal) -> str:
    """Serializa centavos como texto, sem notação científica."""
    return format(valor, "f")


def _formatar_decimal_opcional(valor: Decimal | None) -> str | None:
    if valor is None:
        return None
    return _formatar_decimal(valor)


def _vazio_para_none(valor: Any) -> Any:
    """Converte texto em branco em None; demais tipos seguem para o Pydantic."""
    if isinstance(valor, str):
        texto = valor.strip()
        return texto or None
    return valor


class StatusConciliacao(str, Enum):
    """Desfecho fechado de um item do lote. Não adicionar valores fora desta lista."""

    CONCILIADA = "CONCILIADA"
    DIVERGENCIA_VALOR = "DIVERGENCIA_VALOR"
    DUPLICADA_OU_INVALIDA = "DUPLICADA_OU_INVALIDA"
    SEM_CORRESPONDENCIA = "SEM_CORRESPONDENCIA"


class ItemConciliado(BaseModel):
    """Um resultado de cruzamento, com rastreio opcional e valores em Decimal."""

    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)

    status: StatusConciliacao
    origem: OrigemConciliacao
    motivo: str = Field(..., min_length=1, description="Explicação operacional do desfecho")

    arquivo_xml: str | None = None
    id_lancamento: str | None = None
    chave_acesso: str | None = None
    numero_nf: int | None = None
    serie: int | None = None
    cnpj_emitente: str | None = None
    fornecedor: str | None = None
    data_referencia: date | None = None

    valor_xml: Decimal | None = None
    valor_financeiro: Decimal | None = None
    # Pode ser negativo: a diferença carrega o sinal (financeiro − XML ou o inverso).
    diferenca_valor: Decimal | None = None

    @field_validator(
        "arquivo_xml",
        "id_lancamento",
        "chave_acesso",
        "cnpj_emitente",
        "fornecedor",
        mode="before",
    )
    @classmethod
    def _textos_opcionais(cls, valor: Any) -> Any:
        return _vazio_para_none(valor)

    @field_validator("numero_nf", "serie", mode="before")
    @classmethod
    def _inteiros_opcionais(cls, valor: Any) -> Any:
        return _vazio_para_none(valor)

    @field_validator("data_referencia", mode="before")
    @classmethod
    def _validar_data_referencia(cls, valor: Any) -> date | None:
        valor = _vazio_para_none(valor)
        if valor is None:
            return None
        return normalizar_data(valor)

    @field_validator("valor_xml", "valor_financeiro", mode="before")
    @classmethod
    def _validar_valores(cls, valor: Any) -> Decimal | None:
        valor = _vazio_para_none(valor)
        if valor is None:
            return None
        return normalizar_valor_monetario(valor, permitir_negativo=False)

    @field_validator("diferenca_valor", mode="before")
    @classmethod
    def _validar_diferenca(cls, valor: Any) -> Decimal | None:
        valor = _vazio_para_none(valor)
        if valor is None:
            return None
        return normalizar_valor_monetario(valor, permitir_negativo=True)

    def to_alerta_minimo(self) -> dict[str, Any]:
        """Dict operacional para alerta. Omite chave de acesso e CNPJ (LGPD)."""
        return {
            "status": self.status.value,
            "origem": self.origem,
            "numero_nf": self.numero_nf,
            "fornecedor": self.fornecedor,
            "arquivo_xml": self.arquivo_xml,
            "id_lancamento": self.id_lancamento,
            "valor_xml": _formatar_decimal_opcional(self.valor_xml),
            "valor_financeiro": _formatar_decimal_opcional(self.valor_financeiro),
            "diferenca_valor": _formatar_decimal_opcional(self.diferenca_valor),
            "motivo": self.motivo,
        }


def _valor_referencia_conciliado(item: ItemConciliado) -> Decimal:
    """Um único valor por item conciliado, para não somar XML e financeiro duas vezes.

    Prefere o valor do XML (documento fiscal). Se a nota conciliada só trouxer
    o lançamento, usa o valor financeiro. Itens sem valor contribuem com zero.
    """
    if item.valor_xml is not None:
        return item.valor_xml
    if item.valor_financeiro is not None:
        return item.valor_financeiro
    return _ZERO


def _como_item(item: ItemConciliado | Mapping[str, Any]) -> ItemConciliado:
    if isinstance(item, ItemConciliado):
        return item
    if isinstance(item, Mapping):
        return ItemConciliado.model_validate(dict(item))
    raise TypeError(
        "Item de conciliação deve ser ItemConciliado ou dict compatível, "
        f"recebido {type(item).__name__}."
    )


class ResumoLote(BaseModel):
    """Fotografia imutável de um lote: contadores, totais e a lista de itens."""

    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)

    lote: str = Field(..., min_length=1)
    executado_em: datetime
    total_itens: int = Field(..., ge=0)
    total_conciliadas: int = Field(..., ge=0)
    total_divergencia_valor: int = Field(..., ge=0)
    total_duplicadas_ou_invalidas: int = Field(..., ge=0)
    total_sem_correspondencia: int = Field(..., ge=0)
    valor_total_xml: Decimal
    valor_total_financeiro: Decimal
    valor_total_conciliado: Decimal
    itens: list[ItemConciliado]
    caminho_excel: str | None = None
    caminho_html: str | None = None

    @field_validator("caminho_excel", "caminho_html", mode="before")
    @classmethod
    def _caminhos_opcionais(cls, valor: Any) -> Any:
        return _vazio_para_none(valor)

    @field_validator("itens", mode="before")
    @classmethod
    def _copiar_itens(cls, valor: Any) -> Any:
        # Cópia rasa: quem chamou não altera o resumo ao mexer na lista original.
        if isinstance(valor, Sequence) and not isinstance(valor, (str, bytes)):
            return list(valor)
        return valor

    @field_validator(
        "valor_total_xml",
        "valor_total_financeiro",
        "valor_total_conciliado",
        mode="before",
    )
    @classmethod
    def _validar_totais_monetarios(cls, valor: Any) -> Decimal:
        return normalizar_valor_monetario(valor, permitir_negativo=False)

    @model_validator(mode="after")
    def _conferir_contadores(self) -> Self:
        """Exige soma dos 4 status == total_itens == len(itens), e cada contador fiel à lista."""
        soma_status = (
            self.total_conciliadas
            + self.total_divergencia_valor
            + self.total_duplicadas_ou_invalidas
            + self.total_sem_correspondencia
        )
        quantidade = len(self.itens)
        if not (soma_status == self.total_itens == quantidade):
            raise ValueError(
                "Resumo de lote inconsistente: a soma dos status "
                f"({soma_status}) deve ser igual a total_itens ({self.total_itens}) "
                f"e ao número de itens ({quantidade})."
            )

        observados = {status: 0 for status in StatusConciliacao}
        for item in self.itens:
            observados[item.status] += 1

        declarados = {
            StatusConciliacao.CONCILIADA: self.total_conciliadas,
            StatusConciliacao.DIVERGENCIA_VALOR: self.total_divergencia_valor,
            StatusConciliacao.DUPLICADA_OU_INVALIDA: self.total_duplicadas_ou_invalidas,
            StatusConciliacao.SEM_CORRESPONDENCIA: self.total_sem_correspondencia,
        }
        if observados != declarados:
            def _fmt(mapa: dict[StatusConciliacao, int]) -> str:
                return ", ".join(f"{status.value}={qtd}" for status, qtd in mapa.items())

            raise ValueError(
                "Contadores do resumo não batem com os status dos itens: "
                f"declarado [{_fmt(declarados)}]; observado [{_fmt(observados)}]."
            )
        return self

    @classmethod
    def criar(
        cls,
        lote: str,
        itens: Sequence[ItemConciliado | Mapping[str, Any]],
        *,
        executado_em: datetime | None = None,
        caminho_excel: str | None = None,
        caminho_html: str | None = None,
    ) -> ResumoLote:
        """Monta o resumo calculando contadores e totais a partir dos itens.

        `executado_em` ausente vira o instante atual em UTC.
        `valor_total_conciliado` soma um valor por item CONCILIADA (XML, senão financeiro).
        """
        quando = executado_em if executado_em is not None else datetime.now(timezone.utc)
        itens_tipados = [_como_item(item) for item in itens]

        totais = {status: 0 for status in StatusConciliacao}
        valor_total_xml = _ZERO
        valor_total_financeiro = _ZERO
        valor_total_conciliado = _ZERO

        for item in itens_tipados:
            totais[item.status] += 1
            if item.valor_xml is not None:
                valor_total_xml += item.valor_xml
            if item.valor_financeiro is not None:
                valor_total_financeiro += item.valor_financeiro
            if item.status == StatusConciliacao.CONCILIADA:
                valor_total_conciliado += _valor_referencia_conciliado(item)

        return cls(
            lote=lote,
            executado_em=quando,
            total_itens=len(itens_tipados),
            total_conciliadas=totais[StatusConciliacao.CONCILIADA],
            total_divergencia_valor=totais[StatusConciliacao.DIVERGENCIA_VALOR],
            total_duplicadas_ou_invalidas=totais[StatusConciliacao.DUPLICADA_OU_INVALIDA],
            total_sem_correspondencia=totais[StatusConciliacao.SEM_CORRESPONDENCIA],
            valor_total_xml=valor_total_xml,
            valor_total_financeiro=valor_total_financeiro,
            valor_total_conciliado=valor_total_conciliado,
            itens=itens_tipados,
            caminho_excel=caminho_excel,
            caminho_html=caminho_html,
        )

    @property
    def pendencias(self) -> list[ItemConciliado]:
        """Itens que não fecharam como conciliados."""
        return [item for item in self.itens if item.status != StatusConciliacao.CONCILIADA]

    def to_payload_n8n(self) -> dict[str, Any]:
        """JSON enxuto para o n8n: lote, KPIs, arquivos e pendências sem dados pessoais extras."""
        return {
            "lote": self.lote,
            "executado_em": self.executado_em.isoformat(),
            "kpis": {
                "total_itens": self.total_itens,
                "total_conciliadas": self.total_conciliadas,
                "total_divergencia_valor": self.total_divergencia_valor,
                "total_duplicadas_ou_invalidas": self.total_duplicadas_ou_invalidas,
                "total_sem_correspondencia": self.total_sem_correspondencia,
                "valor_total_xml": _formatar_decimal(self.valor_total_xml),
                "valor_total_financeiro": _formatar_decimal(self.valor_total_financeiro),
                "valor_total_conciliado": _formatar_decimal(self.valor_total_conciliado),
            },
            "arquivos_gerados": {
                "caminho_excel": self.caminho_excel,
                "caminho_html": self.caminho_html,
            },
            "pendencias": [item.to_alerta_minimo() for item in self.pendencias],
        }
