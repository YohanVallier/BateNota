"""Parser seguro de XML de NF-e modelo 55.
Secure XML parser for NF-e model 55 tax documents.

O lote contábil não pode parar por um arquivo ruim: cada falha vira
`XmlReadError`. O parser também recusa DTD e entidades externas (XXE)
antes de interpretar o documento.
The accounting batch must not halt on a single bad file: each failure becomes
an `XmlReadError`. The parser also rejects DTD and external entities (XXE)
before parsing the document.
"""

from __future__ import annotations

import logging
from pathlib import Path

from lxml import etree
from pydantic import ValidationError

from src.models.nfe import Invoice, XmlReadError, strip_digits

logger = logging.getLogger("batenota.parsers.nfe_xml")

# Namespace oficial da NF-e (SEFAZ). A busca usa o nome local da tag para
# aceitar xmlns padrão e prefixos (`nfe:NFe`) com essa mesma URI.
# Official NF-e namespace (SEFAZ). Lookup uses the local tag name to accept
# both default xmlns and prefixed tags (`nfe:NFe`) with the same URI.
NS_NFE = "http://www.portalfiscal.inf.br/nfe"

# Sem resolver entidades, sem baixar DTD e sem árvore gigante (XXE / billion laughs).
# recover=False: XML truncado falha, em vez de virar nota parcial.
# No entity resolution, no DTD downloads, no huge trees (XXE / billion laughs).
# recover=False: truncated XML fails instead of producing a partial invoice.
_SECURE_PARSER = etree.XMLParser(
    resolve_entities=False,
    no_network=True,
    load_dtd=False,
    huge_tree=False,
    recover=False,
)

_FORBIDDEN_MARKERS = (b"<!DOCTYPE", b"<!ENTITY")


def _local_name(tag: object) -> str:
    """Remove o namespace Clark (`{uri}tag`) e ignora nós que não são elemento.
    Strips Clark notation namespace (`{uri}tag`) and ignores non-element nodes.
    """
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1]


def _namespace(tag: object) -> str | None:
    if isinstance(tag, str) and tag.startswith("{") and "}" in tag:
        return tag[1:].split("}", 1)[0]
    return None


def _child(element: etree._Element, name: str) -> etree._Element | None:
    for child in element:
        if _local_name(child.tag) == name:
            return child
    return None


def _text(element: etree._Element | None, path: list[str]) -> str:
    current = element
    for name in path:
        if current is None:
            return ""
        current = _child(current, name)
    if current is None or current.text is None:
        return ""
    return current.text.strip()


def _summarize(exc: Exception) -> str:
    text = " ".join(str(exc).split())
    if len(text) > 500:
        return text[:500] + "..."
    return text


def _key_if_valid(raw: str) -> str | None:
    digits = strip_digits(raw)
    return digits if len(digits) == 44 else None


def _has_dangerous_declaration(raw: bytes) -> bool:
    """Detecta DOCTYPE/ENTITY no bruto, sem decodificar nem expandir o XML.
    Detects DOCTYPE/ENTITY in raw bytes without decoding or expanding XML.
    """
    upper = raw.upper()
    return any(marker in upper for marker in _FORBIDDEN_MARKERS)


def _error(path: Path, reason: str, key: str | None = None) -> XmlReadError:
    logger.warning("XML rejeitado (%s): %s", path.name, reason)
    return XmlReadError(
        source_file=path.name,
        reason=reason,
        access_key=key,
    )


class NFeXmlParser:
    """Lê uma NF-e modelo 55, ou um diretório inteiro, sem derrubar o processo.
    Reads an NF-e model 55 file, or an entire directory, without crashing.
    """

    def parse_file(self, path: Path) -> Invoice | XmlReadError:
        """Converte um XML em `Invoice` ou em erro isolado do arquivo.
        Converts an XML file into an `Invoice` or an isolated file error.
        """
        path = Path(path)
        try:
            raw = path.read_bytes()
        except OSError as exc:
            return _error(
                path,
                f"Não foi possível ler o arquivo: {exc.strerror or exc}",
            )

        if _has_dangerous_declaration(raw):
            return _error(
                path,
                "XML rejeitado: declaração DOCTYPE ou ENTITY não é permitida.",
            )

        try:
            root = etree.fromstring(raw, parser=_SECURE_PARSER)
        except etree.XMLSyntaxError as exc:
            return _error(path, f"XML malformado ou truncado: {_summarize(exc)}")

        return self._interpret(path, root)

    def parse_directory(
        self,
        directory: Path,
    ) -> tuple[list[Invoice], list[XmlReadError]]:
        """Processa os `.xml` em ordem alfabética, isolando a falha de cada arquivo.
        Processes `.xml` files in alphabetical order, isolating each file error.
        """
        directory = Path(directory)
        invoices: list[Invoice] = []
        errors: list[XmlReadError] = []

        if not directory.is_dir():
            errors.append(_error(directory, "Diretório de XML inexistente ou inacessível."))
            return invoices, errors

        files = sorted(
            (
                item
                for item in directory.iterdir()
                if item.is_file() and item.suffix.lower() == ".xml"
            ),
            key=lambda item: item.name,
        )

        for file_path in files:
            try:
                result = self.parse_file(file_path)
            except Exception:
                # Defesa extra: um bug inesperado num arquivo não cancela o lote.
                # Extra defense: an unexpected bug in one file does not cancel the batch.
                logger.exception("Falha inesperada ao processar %s", file_path.name)
                errors.append(_error(file_path, "Falha inesperada ao processar o arquivo."))
                continue

            if isinstance(result, Invoice):
                invoices.append(result)
                logger.info(
                    "NF-e lida: arquivo=%s chave=%s numero=%s valor=%s",
                    result.source_file,
                    result.access_key,
                    result.number,
                    result.total_amount,
                )
            else:
                errors.append(result)

        logger.info(
            "Diretório %s processado: %d NF-e válidas, %d erros.",
            directory,
            len(invoices),
            len(errors),
        )
        return invoices, errors

    def _interpret(
        self,
        path: Path,
        root: etree._Element,
    ) -> Invoice | XmlReadError:
        nfe = self._locate_nfe(path, root)
        if isinstance(nfe, XmlReadError):
            return nfe

        inf = _child(nfe, "infNFe")
        if inf is None:
            return _error(path, "XML sem o elemento infNFe.")

        model = _text(inf, ["ide", "mod"])
        if model != "55":
            return _error(
                path,
                f"Modelo de documento inválido: esperado 55, recebido '{model or 'vazio'}'.",
            )

        raw_key = self._extract_key(root, inf)
        clean_key = _key_if_valid(raw_key)

        # String crua: `Invoice` converte para Decimal. Nunca passar float.
        # Raw string: `Invoice` converts to Decimal. Never pass float.
        total_amount = _text(inf, ["total", "ICMSTot", "vNF"])
        if not total_amount:
            return _error(path, "XML sem a tag obrigatória vNF.", clean_key)

        issue_date = _text(inf, ["ide", "dhEmi"]) or _text(inf, ["ide", "dEmi"])

        try:
            invoice = Invoice(
                access_key=raw_key,
                number=_text(inf, ["ide", "nNF"]),
                series=_text(inf, ["ide", "serie"]),
                issue_date=issue_date,
                issuer_cnpj=_text(inf, ["emit", "CNPJ"]),
                issuer_name=_text(inf, ["emit", "xNome"]),
                recipient_cnpj=_text(inf, ["dest", "CNPJ"]),
                recipient_name=_text(inf, ["dest", "xNome"]),
                total_amount=total_amount,
                source_file=path.name,
            )
        except (ValidationError, ValueError, TypeError) as exc:
            return _error(path, f"NF-e inválida: {_summarize(exc)}", clean_key)

        return invoice

    def _locate_nfe(
        self,
        path: Path,
        root: etree._Element,
    ) -> etree._Element | XmlReadError:
        ns = _namespace(root.tag)
        if ns not in (None, NS_NFE):
            return _error(
                path,
                f"Namespace XML não suportado: '{ns}'.",
            )

        root_name = _local_name(root.tag)
        if root_name == "nfeProc":
            nfe = _child(root, "NFe")
            if nfe is None:
                return _error(path, "XML nfeProc sem o elemento NFe.")
            return nfe
        if root_name == "NFe":
            return root
        return _error(
            path,
            f"Raiz XML não reconhecida: '{root_name or 'desconhecida'}'.",
        )

    @staticmethod
    def _extract_key(root: etree._Element, inf: etree._Element) -> str:
        """Prefere a chave do protocolo; senão, o Id de infNFe sem o prefixo NFe.
        Prefers the protocol key; otherwise uses infNFe Id without the NFe prefix.
        """
        protocol_key = _text(root, ["protNFe", "infProt", "chNFe"])
        if protocol_key:
            return protocol_key

        inf_id = (inf.get("Id") or "").strip()
        if inf_id.startswith("NFe"):
            return inf_id[3:]
        return inf_id
