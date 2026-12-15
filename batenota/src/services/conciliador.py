"""Motor de conciliação entre NF-e (XML) e lançamentos financeiros.

A ordem dos itens do resumo é determinística:
1. Erros de leitura XML, na ordem recebida.
2. Notas válidas ordenadas por ``(arquivo_origem, chave_acesso)``.
   A primeira ocorrência de cada chave neste lote é a que pode casar
   com o financeiro; as seguintes são duplicidade e não consomem lançamento.
3. Lançamentos ainda não consumidos, na ordem recebida.

O pareamento de cada nota inédita é 1-para-1, na ordem acima, entre os
lançamentos ainda livres: primeiro a chave de acesso (``chave_nfe``),
depois a chave composta (CNPJ, número, série).
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any

from src.config import settings
from src.models.financeiro import LancamentoFinanceiro
from src.models.nfe import ErroLeituraXml, NotaFiscal
from src.models.resultado import (
    ItemConciliado,
    OrigemConciliacao,
    ResumoLote,
    StatusConciliacao,
)
from src.parsers.financeiro_parser import FinanceiroParser
from src.parsers.nfe_xml_parser import NFeXmlParser
from src.storage.sqlite_repo import SqliteRepository

logger = logging.getLogger("batenota.services.conciliador")

_ChaveComposta = tuple[str, int, int]
_SUFIXOS_FINANCEIRO = {".csv", ".xlsx"}


def _texto_decimal(valor: Decimal) -> str:
    """Serializa Decimal sem notação científica."""
    return format(valor, "f")


def _validar_tolerancia(valor: Decimal | None) -> Decimal:
    """Garante tolerância monetária em Decimal não negativo. Recusa float."""
    if valor is None:
        return settings.tolerancia_valor
    if isinstance(valor, float):
        raise TypeError(
            "Tolerância monetária em float não é permitida. Use Decimal."
        )
    if not isinstance(valor, Decimal):
        raise TypeError(
            "Tolerância monetária deve ser Decimal, "
            f"recebido {type(valor).__name__}."
        )
    if not valor.is_finite() or valor < 0:
        raise ValueError(
            "Tolerância monetária deve ser um Decimal maior ou igual a zero, "
            f"recebido '{valor}'."
        )
    return valor


def _indexar_lancamentos(
    lancamentos: Sequence[LancamentoFinanceiro],
) -> tuple[dict[str, list[int]], dict[_ChaveComposta, list[int]]]:
    """Agrupa índices de lançamentos preservando a ordem original da sequência."""
    por_chave: dict[str, list[int]] = {}
    por_composta: dict[_ChaveComposta, list[int]] = {}
    for indice, lancamento in enumerate(lancamentos):
        if lancamento.chave_nfe:
            por_chave.setdefault(lancamento.chave_nfe, []).append(indice)
        por_composta.setdefault(lancamento.chave_composta, []).append(indice)
    return por_chave, por_composta


def _escolher_lancamento(
    nota: NotaFiscal,
    por_chave: dict[str, list[int]],
    por_composta: dict[_ChaveComposta, list[int]],
    consumidos: set[int],
) -> int | None:
    """Primeira chave de acesso livre; senão, primeira chave composta livre."""
    for indice in por_chave.get(nota.chave_acesso, ()):
        if indice not in consumidos:
            return indice
    for indice in por_composta.get(nota.chave_composta, ()):
        if indice not in consumidos:
            return indice
    return None


def _localizar_financeiro(diretorio: Path) -> Path:
    """Prioriza ``financeiro.csv``, depois ``financeiro.xlsx``, senão o único arquivo."""
    arquivos = [item for item in diretorio.iterdir() if item.is_file()]
    por_nome = {item.name.lower(): item for item in arquivos}
    for nome in ("financeiro.csv", "financeiro.xlsx"):
        encontrado = por_nome.get(nome)
        if encontrado is not None:
            return encontrado

    candidatos = sorted(
        (item for item in arquivos if item.suffix.lower() in _SUFIXOS_FINANCEIRO),
        key=lambda item: item.name.lower(),
    )
    if len(candidatos) == 1:
        return candidatos[0]
    if not candidatos:
        raise FileNotFoundError(
            f"Nenhum arquivo financeiro encontrado em '{diretorio}'. "
            "Coloque financeiro.csv, financeiro.xlsx ou um único arquivo .csv/.xlsx."
        )
    nomes = ", ".join(item.name for item in candidatos)
    raise FileNotFoundError(
        f"Arquivo financeiro ambíguo em '{diretorio}': {nomes}. "
        "Use o nome financeiro.csv ou financeiro.xlsx, ou deixe apenas um .csv/.xlsx."
    )


class ConciliadorService:
    """Cruza NF-e e financeiro, classifica cada item e opcionalmente grava o histórico."""

    def __init__(
        self,
        repo: SqliteRepository,
        tolerancia_valor: Decimal | None = None,
        nfe_parser: NFeXmlParser | None = None,
        financeiro_parser: FinanceiroParser | None = None,
    ) -> None:
        self._repo = repo
        self._tolerancia = _validar_tolerancia(tolerancia_valor)
        self._nfe_parser = nfe_parser if nfe_parser is not None else NFeXmlParser()
        self._financeiro_parser = (
            financeiro_parser if financeiro_parser is not None else FinanceiroParser()
        )

    def conciliar(
        self,
        lote: str,
        notas: Sequence[NotaFiscal],
        erros_xml: Sequence[ErroLeituraXml],
        lancamentos: Sequence[LancamentoFinanceiro],
        persistir: bool = True,
    ) -> ResumoLote:
        """Aplica a precedência do lote e devolve o resumo calculado.

        Duplicidade histórica ou no próprio lote não consome lançamento e
        não entra em ``notas_novas``. Só as notas inéditas são gravadas
        quando ``persistir`` é verdadeiro.
        """
        logger.info(
            "Iniciando conciliação do lote %s: notas=%d erros_xml=%d "
            "lancamentos=%d tolerancia=%s",
            lote,
            len(notas),
            len(erros_xml),
            len(lancamentos),
            _texto_decimal(self._tolerancia),
        )

        itens: list[ItemConciliado] = [
            self._item_xml_invalido(erro) for erro in erros_xml
        ]

        notas_ordenadas = sorted(
            notas,
            key=lambda nota: (nota.arquivo_origem, nota.chave_acesso),
        )
        historico = self._repo.buscar_chaves_existentes(
            nota.chave_acesso for nota in notas_ordenadas
        )
        por_chave, por_composta = _indexar_lancamentos(lancamentos)

        notas_novas: list[NotaFiscal] = []
        chaves_vistas: set[str] = set()
        primeiro_arquivo: dict[str, str] = {}
        consumidos: set[int] = set()

        for nota in notas_ordenadas:
            registro = historico.get(nota.chave_acesso)
            if registro is not None:
                itens.append(self._item_duplicada_historico(nota, registro))
                continue
            if nota.chave_acesso in chaves_vistas:
                itens.append(
                    self._item_duplicada_lote(
                        nota,
                        primeiro_arquivo[nota.chave_acesso],
                    )
                )
                continue

            chaves_vistas.add(nota.chave_acesso)
            primeiro_arquivo[nota.chave_acesso] = nota.arquivo_origem
            notas_novas.append(nota)

            indice = _escolher_lancamento(nota, por_chave, por_composta, consumidos)
            if indice is None:
                itens.append(self._item_apenas_xml(nota))
                continue
            consumidos.add(indice)
            itens.append(self._item_par(nota, lancamentos[indice]))

        for indice, lancamento in enumerate(lancamentos):
            if indice not in consumidos:
                itens.append(self._item_apenas_financeiro(lancamento))

        resumo = ResumoLote.criar(lote=lote, itens=itens)
        if persistir:
            self._repo.registrar_execucao(resumo, notas_novas)

        logger.info(
            "Lote %s conciliado: itens=%d conciliadas=%d divergencias=%d "
            "duplicadas_ou_invalidas=%d sem_correspondencia=%d "
            "notas_novas=%d persistido=%s",
            resumo.lote,
            resumo.total_itens,
            resumo.total_conciliadas,
            resumo.total_divergencia_valor,
            resumo.total_duplicadas_ou_invalidas,
            resumo.total_sem_correspondencia,
            len(notas_novas),
            persistir,
        )
        return resumo

    def processar_diretorio(
        self,
        lote: str,
        diretorio_lote: Path,
        persistir: bool = True,
    ) -> ResumoLote:
        """Lê os XMLs e o financeiro de um diretório e delega a ``conciliar``."""
        diretorio = Path(diretorio_lote)
        if not diretorio.is_dir():
            raise FileNotFoundError(
                f"Diretório do lote não encontrado: '{diretorio}'."
            )

        diretorio_xml = diretorio / "xmls"
        if not diretorio_xml.is_dir():
            diretorio_xml = diretorio

        arquivo_financeiro = _localizar_financeiro(diretorio)
        logger.info(
            "Processando lote %s: xmls=%s financeiro=%s",
            lote,
            diretorio_xml,
            arquivo_financeiro.name,
        )
        notas, erros = self._nfe_parser.parse_directory(diretorio_xml)
        lancamentos = self._financeiro_parser.parse(arquivo_financeiro)
        return self.conciliar(
            lote,
            notas,
            erros,
            lancamentos,
            persistir=persistir,
        )

    def _item_xml_invalido(self, erro: ErroLeituraXml) -> ItemConciliado:
        return ItemConciliado(
            status=StatusConciliacao.DUPLICADA_OU_INVALIDA,
            origem="XML_INVALIDO",
            motivo=f"XML inválido: {erro.motivo}",
            arquivo_xml=erro.arquivo_origem,
            chave_acesso=erro.chave_acesso,
        )

    def _item_duplicada_historico(
        self,
        nota: NotaFiscal,
        registro: dict[str, Any],
    ) -> ItemConciliado:
        primeiro_lote = registro.get("primeiro_lote", "")
        processado_em = registro.get("processado_em", "")
        return self._item_nota(
            nota,
            status=StatusConciliacao.DUPLICADA_OU_INVALIDA,
            origem="APENAS_XML",
            motivo=(
                "Chave de acesso já processada no lote "
                f"'{primeiro_lote}' em {processado_em}."
            ),
        )

    def _item_duplicada_lote(
        self,
        nota: NotaFiscal,
        arquivo_anterior: str,
    ) -> ItemConciliado:
        return self._item_nota(
            nota,
            status=StatusConciliacao.DUPLICADA_OU_INVALIDA,
            origem="APENAS_XML",
            motivo=(
                "Chave de acesso duplicada neste lote; "
                f"a primeira ocorrência está em '{arquivo_anterior}'."
            ),
        )

    def _item_par(
        self,
        nota: NotaFiscal,
        lancamento: LancamentoFinanceiro,
    ) -> ItemConciliado:
        diferenca = nota.valor_total - lancamento.valor_lancado
        if abs(diferenca) <= self._tolerancia:
            status = StatusConciliacao.CONCILIADA
            if diferenca == 0:
                motivo = "NF-e e lançamento financeiro conferem dentro da tolerância."
            else:
                motivo = (
                    "NF-e e lançamento financeiro conferem dentro da tolerância "
                    f"de {_texto_decimal(self._tolerancia)} "
                    f"(diferença {_texto_decimal(diferenca)})."
                )
        else:
            status = StatusConciliacao.DIVERGENCIA_VALOR
            motivo = (
                "Divergência de valor entre a NF-e e o lançamento: "
                f"diferença {_texto_decimal(diferenca)} "
                f"(XML {_texto_decimal(nota.valor_total)} − financeiro "
                f"{_texto_decimal(lancamento.valor_lancado)})."
            )
        return self._item_nota(
            nota,
            status=status,
            origem="XML_E_FINANCEIRO",
            motivo=motivo,
            lancamento=lancamento,
            diferenca=diferenca,
        )

    def _item_apenas_xml(self, nota: NotaFiscal) -> ItemConciliado:
        return self._item_nota(
            nota,
            status=StatusConciliacao.SEM_CORRESPONDENCIA,
            origem="APENAS_XML",
            motivo="NF-e sem lançamento financeiro correspondente.",
        )

    def _item_apenas_financeiro(
        self,
        lancamento: LancamentoFinanceiro,
    ) -> ItemConciliado:
        return ItemConciliado(
            status=StatusConciliacao.SEM_CORRESPONDENCIA,
            origem="APENAS_FINANCEIRO",
            motivo="Lançamento financeiro sem NF-e correspondente.",
            id_lancamento=lancamento.id_lancamento,
            chave_acesso=lancamento.chave_nfe,
            numero_nf=lancamento.numero_nf,
            serie=lancamento.serie,
            cnpj_emitente=lancamento.cnpj_emitente,
            fornecedor=lancamento.fornecedor,
            data_referencia=lancamento.data_vencimento,
            valor_financeiro=lancamento.valor_lancado,
        )

    def _item_nota(
        self,
        nota: NotaFiscal,
        *,
        status: StatusConciliacao,
        origem: OrigemConciliacao,
        motivo: str,
        lancamento: LancamentoFinanceiro | None = None,
        diferenca: Decimal | None = None,
    ) -> ItemConciliado:
        return ItemConciliado(
            status=status,
            origem=origem,
            motivo=motivo,
            arquivo_xml=nota.arquivo_origem,
            id_lancamento=None if lancamento is None else lancamento.id_lancamento,
            chave_acesso=nota.chave_acesso,
            numero_nf=nota.numero,
            serie=nota.serie,
            cnpj_emitente=nota.emitente_cnpj,
            fornecedor=(
                nota.emitente_nome if lancamento is None else lancamento.fornecedor
            ),
            data_referencia=nota.data_emissao,
            valor_xml=nota.valor_total,
            valor_financeiro=None if lancamento is None else lancamento.valor_lancado,
            diferenca_valor=diferenca,
        )
