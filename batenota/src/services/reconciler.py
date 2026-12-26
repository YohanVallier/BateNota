"""Motor de conciliação entre NF-e (XML) e lançamentos financeiros.
Reconciliation engine between NF-e (XML) and financial ledger entries.

A ordem dos itens do resumo é determinística:
The order of items in the summary is deterministic:
1. Erros de leitura XML, na ordem recebida. / XML read errors, in received order.
2. Notas válidas ordenadas por `(source_file, access_key)`.
   A primeira ocorrência de cada chave neste lote é a que pode casar
   com o financeiro; as seguintes são duplicidade e não consomem lançamento.
   Valid invoices sorted by `(source_file, access_key)`. The first occurrence
   can match a financial entry; subsequent ones are duplicates and do not consume entries.
3. Lançamentos ainda não consumidos, na ordem recebida. / Unconsumed entries, in received order.

O pareamento de cada nota inédita é 1-para-1, na ordem acima, entre os
lançamentos ainda livres: primeiro a chave de acesso (`nfe_key`),
depois a chave composta (CNPJ, número, série).
Matching is 1-to-1 among still-free entries: access key first, then composite key.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any

from src.config import settings
from src.models.financial import FinancialEntry
from src.models.nfe import Invoice, XmlReadError
from src.models.result import (
    BatchSummary,
    ReconciledItem,
    ReconciliationOrigin,
    ReconciliationStatus,
)
from src.parsers.financial_parser import FinancialParser
from src.parsers.nfe_xml_parser import NFeXmlParser
from src.storage.sqlite_repo import SqliteRepository

logger = logging.getLogger("batenota.services.reconciler")

_CompositeKey = tuple[str, int, int]
_FINANCIAL_SUFFIXES = {".csv", ".xlsx"}


def _decimal_text(value: Decimal) -> str:
    """Serializa Decimal sem notação científica.
    Serializes Decimal without scientific notation.
    """
    return format(value, "f")


def _validate_tolerance(value: Decimal | None) -> Decimal:
    """Garante tolerância monetária em Decimal não negativo. Recusa float.
    Ensures monetary tolerance is a non-negative Decimal. Rejects float.
    """
    if value is None:
        return settings.value_tolerance
    if isinstance(value, float):
        raise TypeError(
            "Tolerância monetária em float não é permitida. Use Decimal."
        )
    if not isinstance(value, Decimal):
        raise TypeError(
            "Tolerância monetária deve ser Decimal, "
            f"recebido {type(value).__name__}."
        )
    if not value.is_finite() or value < 0:
        raise ValueError(
            "Tolerância monetária deve ser um Decimal maior ou igual a zero, "
            f"recebido '{value}'."
        )
    return value


def _index_entries(
    entries: Sequence[FinancialEntry],
) -> tuple[dict[str, list[int]], dict[_CompositeKey, list[int]]]:
    """Agrupa índices de lançamentos preservando a ordem original da sequência.
    Groups entry indices while preserving the original sequence order.
    """
    by_key: dict[str, list[int]] = {}
    by_composite: dict[_CompositeKey, list[int]] = {}
    for index, entry in enumerate(entries):
        if entry.nfe_key:
            by_key.setdefault(entry.nfe_key, []).append(index)
        by_composite.setdefault(entry.composite_key, []).append(index)
    return by_key, by_composite


def _choose_entry(
    invoice: Invoice,
    by_key: dict[str, list[int]],
    by_composite: dict[_CompositeKey, list[int]],
    consumed: set[int],
) -> int | None:
    """Primeira chave de acesso livre; senão, primeira chave composta livre.
    First free access key match; otherwise first free composite key match.
    """
    for index in by_key.get(invoice.access_key, ()):
        if index not in consumed:
            return index
    for index in by_composite.get(invoice.composite_key, ()):
        if index not in consumed:
            return index
    return None


def _locate_financial_file(directory: Path) -> Path:
    """Prioriza `financial.csv`/`financeiro.csv`, depois `.xlsx`, senão o único arquivo.
    Prefers `financial.csv`/`financeiro.csv`, then `.xlsx`, else the single spreadsheet.
    """
    files = [item for item in directory.iterdir() if item.is_file()]
    by_name = {item.name.lower(): item for item in files}
    for name in ("financial.csv", "financial.xlsx", "financeiro.csv", "financeiro.xlsx"):
        found = by_name.get(name)
        if found is not None:
            return found

    candidates = sorted(
        (item for item in files if item.suffix.lower() in _FINANCIAL_SUFFIXES),
        key=lambda item: item.name.lower(),
    )
    if len(candidates) == 1:
        return candidates[0]
    if not candidates:
        raise FileNotFoundError(
            f"Nenhum arquivo financeiro encontrado em '{directory}'. "
            "Coloque financial.csv, financial.xlsx ou um único arquivo .csv/.xlsx."
        )
    names = ", ".join(item.name for item in candidates)
    raise FileNotFoundError(
        f"Arquivo financeiro ambíguo em '{directory}': {names}. "
        "Use o nome financial.csv ou financial.xlsx, ou deixe apenas um .csv/.xlsx."
    )


class ReconcilerService:
    """Cruza NF-e e financeiro, classifica cada item e opcionalmente grava o histórico.
    Matches NF-e and financial entries, classifies each item, and optionally persists history.
    """

    def __init__(
        self,
        repo: SqliteRepository,
        value_tolerance: Decimal | None = None,
        nfe_parser: NFeXmlParser | None = None,
        financial_parser: FinancialParser | None = None,
    ) -> None:
        self._repo = repo
        self._tolerance = _validate_tolerance(value_tolerance)
        self._nfe_parser = nfe_parser if nfe_parser is not None else NFeXmlParser()
        self._financial_parser = (
            financial_parser if financial_parser is not None else FinancialParser()
        )

    def reconcile(
        self,
        batch: str,
        invoices: Sequence[Invoice],
        xml_errors: Sequence[XmlReadError],
        entries: Sequence[FinancialEntry],
        persist: bool = True,
    ) -> BatchSummary:
        """Aplica a precedência do lote e devolve o resumo calculado.
        Applies batch precedence rules and returns the computed summary.

        Duplicidade histórica ou no próprio lote não consome lançamento e
        não entra em `new_invoices`. Só as notas inéditas são gravadas
        quando `persist` é verdadeiro.
        Historical or in-batch duplicates do not consume entries and are not
        recorded in `new_invoices`. Only new invoices are persisted when `persist` is True.
        """
        logger.info(
            "Iniciando conciliação do lote %s: notas=%d erros_xml=%d "
            "lancamentos=%d tolerancia=%s",
            batch,
            len(invoices),
            len(xml_errors),
            len(entries),
            _decimal_text(self._tolerance),
        )

        items: list[ReconciledItem] = [
            self._invalid_xml_item(err) for err in xml_errors
        ]

        sorted_invoices = sorted(
            invoices,
            key=lambda inv: (inv.source_file, inv.access_key),
        )
        history = self._repo.find_existing_keys(
            inv.access_key for inv in sorted_invoices
        )
        by_key, by_composite = _index_entries(entries)

        new_invoices: list[Invoice] = []
        seen_keys: set[str] = set()
        first_file: dict[str, str] = {}
        consumed: set[int] = set()

        for invoice in sorted_invoices:
            record = history.get(invoice.access_key)
            if record is not None:
                items.append(self._historical_duplicate_item(invoice, record))
                continue
            if invoice.access_key in seen_keys:
                items.append(
                    self._in_batch_duplicate_item(
                        invoice,
                        first_file[invoice.access_key],
                    )
                )
                continue

            seen_keys.add(invoice.access_key)
            first_file[invoice.access_key] = invoice.source_file
            new_invoices.append(invoice)

            index = _choose_entry(invoice, by_key, by_composite, consumed)
            if index is None:
                items.append(self._xml_only_item(invoice))
                continue
            consumed.add(index)
            items.append(self._paired_item(invoice, entries[index]))

        for index, entry in enumerate(entries):
            if index not in consumed:
                items.append(self._financial_only_item(entry))

        summary = BatchSummary.create(batch=batch, items=items)
        if persist:
            self._repo.record_run(summary, new_invoices)

        logger.info(
            "Lote %s conciliado: itens=%d conciliadas=%d divergencias=%d "
            "duplicadas_ou_invalidas=%d sem_correspondencia=%d "
            "notas_novas=%d persistido=%s",
            summary.batch,
            summary.total_items,
            summary.total_reconciled,
            summary.total_amount_mismatch,
            summary.total_duplicate_or_invalid,
            summary.total_unmatched,
            len(new_invoices),
            persist,
        )
        return summary

    def process_directory(
        self,
        batch: str,
        batch_dir: Path,
        persist: bool = True,
    ) -> BatchSummary:
        """Lê os XMLs e o financeiro de um diretório e delega a `reconcile`.
        Reads XMLs and financial spreadsheet from a directory and delegates to `reconcile`.
        """
        directory = Path(batch_dir)
        if not directory.is_dir():
            raise FileNotFoundError(
                f"Diretório do lote não encontrado: '{directory}'."
            )

        xml_dir = directory / "xmls"
        if not xml_dir.is_dir():
            xml_dir = directory

        financial_file = _locate_financial_file(directory)
        logger.info(
            "Processando lote %s: xmls=%s financeiro=%s",
            batch,
            xml_dir,
            financial_file.name,
        )
        invoices, errors = self._nfe_parser.parse_directory(xml_dir)
        entries = self._financial_parser.parse(financial_file)
        return self.reconcile(
            batch,
            invoices,
            errors,
            entries,
            persist=persist,
        )

    def _invalid_xml_item(self, error: XmlReadError) -> ReconciledItem:
        return ReconciledItem(
            status=ReconciliationStatus.DUPLICADA_OU_INVALIDA,
            origin="XML_INVALIDO",
            reason=f"XML inválido: {error.reason}",
            xml_file=error.source_file,
            access_key=error.access_key,
        )

    def _historical_duplicate_item(
        self,
        invoice: Invoice,
        record: dict[str, Any],
    ) -> ReconciledItem:
        first_batch = record.get("primeiro_lote", "")
        processed_at = record.get("processado_em", "")
        return self._invoice_item(
            invoice,
            status=ReconciliationStatus.DUPLICADA_OU_INVALIDA,
            origin="APENAS_XML",
            reason=(
                "Chave de acesso já processada no lote "
                f"'{first_batch}' em {processed_at}."
            ),
        )

    def _in_batch_duplicate_item(
        self,
        invoice: Invoice,
        previous_file: str,
    ) -> ReconciledItem:
        return self._invoice_item(
            invoice,
            status=ReconciliationStatus.DUPLICADA_OU_INVALIDA,
            origin="APENAS_XML",
            reason=(
                "Chave de acesso duplicada neste lote; "
                f"a primeira ocorrência está em '{previous_file}'."
            ),
        )

    def _paired_item(
        self,
        invoice: Invoice,
        entry: FinancialEntry,
    ) -> ReconciledItem:
        diff = invoice.total_amount - entry.entry_amount
        if abs(diff) <= self._tolerance:
            status = ReconciliationStatus.CONCILIADA
            if diff == 0:
                reason = "NF-e e lançamento financeiro conferem dentro da tolerância."
            else:
                reason = (
                    "NF-e e lançamento financeiro conferem dentro da tolerância "
                    f"de {_decimal_text(self._tolerance)} "
                    f"(diferença {_decimal_text(diff)})."
                )
        else:
            status = ReconciliationStatus.DIVERGENCIA_VALOR
            reason = (
                "Divergência de valor entre a NF-e e o lançamento: "
                f"diferença {_decimal_text(diff)} "
                f"(XML {_decimal_text(invoice.total_amount)} − financeiro "
                f"{_decimal_text(entry.entry_amount)})."
            )
        return self._invoice_item(
            invoice,
            status=status,
            origin="XML_E_FINANCEIRO",
            reason=reason,
            entry=entry,
            diff=diff,
        )

    def _xml_only_item(self, invoice: Invoice) -> ReconciledItem:
        return self._invoice_item(
            invoice,
            status=ReconciliationStatus.SEM_CORRESPONDENCIA,
            origin="APENAS_XML",
            reason="NF-e sem lançamento financeiro correspondente.",
        )

    def _financial_only_item(
        self,
        entry: FinancialEntry,
    ) -> ReconciledItem:
        return ReconciledItem(
            status=ReconciliationStatus.SEM_CORRESPONDENCIA,
            origin="APENAS_FINANCEIRO",
            reason="Lançamento financeiro sem NF-e correspondente.",
            entry_id=entry.entry_id,
            access_key=entry.nfe_key,
            invoice_number=entry.invoice_number,
            series=entry.series,
            issuer_cnpj=entry.issuer_cnpj,
            supplier=entry.supplier,
            reference_date=entry.due_date,
            financial_amount=entry.entry_amount,
        )

    def _invoice_item(
        self,
        invoice: Invoice,
        *,
        status: ReconciliationStatus,
        origin: ReconciliationOrigin,
        reason: str,
        entry: FinancialEntry | None = None,
        diff: Decimal | None = None,
    ) -> ReconciledItem:
        return ReconciledItem(
            status=status,
            origin=origin,
            reason=reason,
            xml_file=invoice.source_file,
            entry_id=None if entry is None else entry.entry_id,
            access_key=invoice.access_key,
            invoice_number=invoice.number,
            series=invoice.series,
            issuer_cnpj=invoice.issuer_cnpj,
            supplier=invoice.issuer_name if entry is None else entry.supplier,
            reference_date=invoice.issue_date,
            xml_amount=invoice.total_amount,
            financial_amount=None if entry is None else entry.entry_amount,
            amount_diff=diff,
        )
