"""Parser seguro de XML de NF-e modelo 55.

O lote contábil não pode parar por um arquivo ruim: cada falha vira
`ErroLeituraXml`. O parser também recusa DTD e entidades externas (XXE)
antes de interpretar o documento.
"""

from __future__ import annotations

import logging
from pathlib import Path

from lxml import etree
from pydantic import ValidationError

from src.models.nfe import ErroLeituraXml, NotaFiscal, limpar_digitos

logger = logging.getLogger("batenota.parsers.nfe_xml")

# Namespace oficial da NF-e (SEFAZ). A busca usa o nome local da tag para
# aceitar xmlns padrão e prefixos (`nfe:NFe`) com essa mesma URI.
NS_NFE = "http://www.portalfiscal.inf.br/nfe"

# Sem resolver entidades, sem baixar DTD e sem árvore gigante (XXE / billion laughs).
# recover=False: XML truncado falha, em vez de virar nota parcial.
_PARSER_SEGURO = etree.XMLParser(
    resolve_entities=False,
    no_network=True,
    load_dtd=False,
    huge_tree=False,
    recover=False,
)

_MARCAS_PROIBIDAS = (b"<!DOCTYPE", b"<!ENTITY")


def _nome_local(tag: object) -> str:
    """Remove o namespace Clark (`{uri}tag`) e ignora nós que não são elemento."""
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1]


def _namespace(tag: object) -> str | None:
    if isinstance(tag, str) and tag.startswith("{") and "}" in tag:
        return tag[1:].split("}", 1)[0]
    return None


def _filho(elemento: etree._Element, nome: str) -> etree._Element | None:
    for filho in elemento:
        if _nome_local(filho.tag) == nome:
            return filho
    return None


def _texto(elemento: etree._Element | None, caminho: list[str]) -> str:
    atual = elemento
    for nome in caminho:
        if atual is None:
            return ""
        atual = _filho(atual, nome)
    if atual is None or atual.text is None:
        return ""
    return atual.text.strip()


def _resumir(exc: Exception) -> str:
    texto = " ".join(str(exc).split())
    if len(texto) > 500:
        return texto[:500] + "..."
    return texto


def _chave_se_valida(bruta: str) -> str | None:
    digitos = limpar_digitos(bruta)
    return digitos if len(digitos) == 44 else None


def _contem_declaracao_perigosa(bruto: bytes) -> bool:
    """Detecta DOCTYPE/ENTITY no bruto, sem decodificar nem expandir o XML."""
    maiusculo = bruto.upper()
    return any(marca in maiusculo for marca in _MARCAS_PROIBIDAS)


def _erro(caminho: Path, motivo: str, chave: str | None = None) -> ErroLeituraXml:
    logger.warning("XML rejeitado (%s): %s", caminho.name, motivo)
    return ErroLeituraXml(
        arquivo_origem=caminho.name,
        motivo=motivo,
        chave_acesso=chave,
    )


class NFeXmlParser:
    """Lê uma NF-e modelo 55, ou um diretório inteiro, sem derrubar o processo."""

    def parse_file(self, caminho: Path) -> NotaFiscal | ErroLeituraXml:
        """Converte um XML em `NotaFiscal` ou em erro isolado do arquivo."""
        caminho = Path(caminho)
        try:
            bruto = caminho.read_bytes()
        except OSError as exc:
            return _erro(
                caminho,
                f"Não foi possível ler o arquivo: {exc.strerror or exc}",
            )

        if _contem_declaracao_perigosa(bruto):
            return _erro(
                caminho,
                "XML rejeitado: declaração DOCTYPE ou ENTITY não é permitida.",
            )

        try:
            raiz = etree.fromstring(bruto, parser=_PARSER_SEGURO)
        except etree.XMLSyntaxError as exc:
            return _erro(caminho, f"XML malformado ou truncado: {_resumir(exc)}")

        return self._interpretar(caminho, raiz)

    def parse_directory(
        self,
        diretorio: Path,
    ) -> tuple[list[NotaFiscal], list[ErroLeituraXml]]:
        """Processa os `.xml` em ordem alfabética, isolando a falha de cada arquivo."""
        diretorio = Path(diretorio)
        notas: list[NotaFiscal] = []
        erros: list[ErroLeituraXml] = []

        if not diretorio.is_dir():
            erros.append(_erro(diretorio, "Diretório de XML inexistente ou inacessível."))
            return notas, erros

        arquivos = sorted(
            (
                item
                for item in diretorio.iterdir()
                if item.is_file() and item.suffix.lower() == ".xml"
            ),
            key=lambda item: item.name,
        )

        for arquivo in arquivos:
            try:
                resultado = self.parse_file(arquivo)
            except Exception:
                # Defesa extra: um bug inesperado num arquivo não cancela o lote.
                logger.exception("Falha inesperada ao processar %s", arquivo.name)
                erros.append(_erro(arquivo, "Falha inesperada ao processar o arquivo."))
                continue

            if isinstance(resultado, NotaFiscal):
                notas.append(resultado)
                logger.info(
                    "NF-e lida: arquivo=%s chave=%s numero=%s valor=%s",
                    resultado.arquivo_origem,
                    resultado.chave_acesso,
                    resultado.numero,
                    resultado.valor_total,
                )
            else:
                erros.append(resultado)

        logger.info(
            "Diretório %s processado: %d NF-e válidas, %d erros.",
            diretorio,
            len(notas),
            len(erros),
        )
        return notas, erros

    def _interpretar(
        self,
        caminho: Path,
        raiz: etree._Element,
    ) -> NotaFiscal | ErroLeituraXml:
        nfe = self._localizar_nfe(caminho, raiz)
        if isinstance(nfe, ErroLeituraXml):
            return nfe

        inf = _filho(nfe, "infNFe")
        if inf is None:
            return _erro(caminho, "XML sem o elemento infNFe.")

        modelo = _texto(inf, ["ide", "mod"])
        if modelo != "55":
            return _erro(
                caminho,
                f"Modelo de documento inválido: esperado 55, recebido '{modelo or 'vazio'}'.",
            )

        chave_bruta = self._extrair_chave(raiz, inf)
        chave_limpa = _chave_se_valida(chave_bruta)

        # String crua: `NotaFiscal` converte para Decimal. Nunca passar float.
        valor_total = _texto(inf, ["total", "ICMSTot", "vNF"])
        if not valor_total:
            return _erro(caminho, "XML sem a tag obrigatória vNF.", chave_limpa)

        data_emissao = _texto(inf, ["ide", "dhEmi"]) or _texto(inf, ["ide", "dEmi"])

        try:
            nota = NotaFiscal(
                chave_acesso=chave_bruta,
                numero=_texto(inf, ["ide", "nNF"]),
                serie=_texto(inf, ["ide", "serie"]),
                data_emissao=data_emissao,
                emitente_cnpj=_texto(inf, ["emit", "CNPJ"]),
                emitente_nome=_texto(inf, ["emit", "xNome"]),
                destinatario_cnpj=_texto(inf, ["dest", "CNPJ"]),
                destinatario_nome=_texto(inf, ["dest", "xNome"]),
                valor_total=valor_total,
                arquivo_origem=caminho.name,
            )
        except (ValidationError, ValueError, TypeError) as exc:
            return _erro(caminho, f"NF-e inválida: {_resumir(exc)}", chave_limpa)

        return nota

    def _localizar_nfe(
        self,
        caminho: Path,
        raiz: etree._Element,
    ) -> etree._Element | ErroLeituraXml:
        namespace = _namespace(raiz.tag)
        if namespace not in (None, NS_NFE):
            return _erro(
                caminho,
                f"Namespace XML não suportado: '{namespace}'.",
            )

        nome_raiz = _nome_local(raiz.tag)
        if nome_raiz == "nfeProc":
            nfe = _filho(raiz, "NFe")
            if nfe is None:
                return _erro(caminho, "XML nfeProc sem o elemento NFe.")
            return nfe
        if nome_raiz == "NFe":
            return raiz
        return _erro(
            caminho,
            f"Raiz XML não reconhecida: '{nome_raiz or 'desconhecida'}'.",
        )

    @staticmethod
    def _extrair_chave(raiz: etree._Element, inf: etree._Element) -> str:
        """Prefere a chave do protocolo; senão, o Id de infNFe sem o prefixo NFe."""
        chave_protocolo = _texto(raiz, ["protNFe", "infProt", "chNFe"])
        if chave_protocolo:
            return chave_protocolo

        id_inf = (inf.get("Id") or "").strip()
        if id_inf.startswith("NFe"):
            return id_inf[3:]
        return id_inf
