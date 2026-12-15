"""Testes da camada de parsers seguros (NF-e XML e financeiro)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from openpyxl import Workbook

from src.models.nfe import ErroLeituraXml, NotaFiscal
from src.parsers import FinanceiroParser, NFeXmlParser, parse_financeiro

RAIZ = Path(__file__).resolve().parents[1]
AMOSTRA = RAIZ / "data" / "sample"
NS_NFE = "http://www.portalfiscal.inf.br/nfe"
CHAVE_44 = "35261110000001000190550010000010011079269199"


def _gravar(diretorio: Path, nome: str, conteudo: str) -> Path:
    destino = diretorio / nome
    destino.write_text(conteudo, encoding="utf-8")
    return destino


def _xml_nfe(
    *,
    mod: str = "55",
    valor: str | None = "1250.40",
    data_tag: str = "<dhEmi>2026-11-01T10:30:00-03:00</dhEmi>",
    envelopar: bool = True,
    cnpj_emitente: str = "10.000.001/0001-90",
) -> str:
    bloco_valor = f"<vNF>{valor}</vNF>" if valor is not None else "<vProd>10.00</vProd>"
    corpo = f"""<NFe xmlns="{NS_NFE}">
  <infNFe Id="NFe{CHAVE_44}" versao="4.00">
    <ide>
      <mod>{mod}</mod>
      <serie>1</serie>
      <nNF>1001</nNF>
      {data_tag}
    </ide>
    <emit>
      <CNPJ>{cnpj_emitente}</CNPJ>
      <xNome>DISTRIBUIDORA EXEMPLO ALFA LTDA</xNome>
    </emit>
    <dest>
      <CNPJ>11.222.333/0001-81</CNPJ>
      <xNome>COMERCIO EXEMPLO HORIZONTE LTDA</xNome>
    </dest>
    <total>
      <ICMSTot>
        {bloco_valor}
      </ICMSTot>
    </total>
  </infNFe>
</NFe>"""
    if not envelopar:
        return f'<?xml version="1.0" encoding="UTF-8"?>\n{corpo}\n'
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<nfeProc xmlns="{NS_NFE}" versao="4.00">
  {corpo}
  <protNFe versao="4.00">
    <infProt>
      <chNFe>{CHAVE_44}</chNFe>
    </infProt>
  </protNFe>
</nfeProc>
"""


def test_xml_nfe_55_valido_decimal_chave_e_cnpj(tmp_path: Path) -> None:
    arquivo = _gravar(tmp_path, "nota_valida.xml", _xml_nfe())

    resultado = NFeXmlParser().parse_file(arquivo)

    assert isinstance(resultado, NotaFiscal)
    assert type(resultado.valor_total) is Decimal
    assert resultado.valor_total == Decimal("1250.40")
    assert resultado.valor_total.as_tuple().exponent == -2
    assert resultado.chave_acesso == CHAVE_44
    assert len(resultado.chave_acesso) == 44
    assert resultado.emitente_cnpj == "10000001000190"
    assert resultado.destinatario_cnpj == "11222333000181"
    assert resultado.numero == 1001
    assert resultado.serie == 1
    assert resultado.data_emissao == date(2026, 11, 1)
    assert resultado.arquivo_origem == "nota_valida.xml"
    assert "/" not in resultado.arquivo_origem


def test_xml_nfe_direto_usa_demi_e_id_da_chave(tmp_path: Path) -> None:
    arquivo = _gravar(
        tmp_path,
        "nfe_direta.xml",
        _xml_nfe(envelopar=False, data_tag="<dEmi>2026-11-01</dEmi>"),
    )

    resultado = NFeXmlParser().parse_file(arquivo)

    assert isinstance(resultado, NotaFiscal)
    assert resultado.chave_acesso == CHAVE_44
    assert resultado.data_emissao == date(2026, 11, 1)
    assert resultado.valor_total == Decimal("1250.40")


def test_xml_corrompido_retorna_erro_sem_excecao(tmp_path: Path) -> None:
    truncado = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<nfeProc xmlns="{NS_NFE}">\n'
        "  <NFe><infNFe><ide><mod>55</mod>\n"
        "<!-- truncado -->"
    )
    arquivo = _gravar(tmp_path, "nfe_truncada.xml", truncado)

    resultado = NFeXmlParser().parse_file(arquivo)

    assert isinstance(resultado, ErroLeituraXml)
    assert resultado.arquivo_origem == "nfe_truncada.xml"
    assert resultado.motivo


def test_xml_sem_vnf_ou_modelo_diferente_de_55(tmp_path: Path) -> None:
    sem_valor = _gravar(tmp_path, "sem_vnf.xml", _xml_nfe(valor=None))
    outro_modelo = _gravar(tmp_path, "modelo_65.xml", _xml_nfe(mod="65"))
    parser = NFeXmlParser()

    erro_valor = parser.parse_file(sem_valor)
    erro_modelo = parser.parse_file(outro_modelo)

    assert isinstance(erro_valor, ErroLeituraXml)
    assert "vNF" in erro_valor.motivo
    assert isinstance(erro_modelo, ErroLeituraXml)
    assert "55" in erro_modelo.motivo


def test_xxe_bloqueado_sem_vazar_passwd(tmp_path: Path) -> None:
    malicioso = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE nfe [
  <!ENTITY xxe SYSTEM "file:///etc/passwd">
]>
<NFe xmlns="{NS_NFE}">
  <infNFe Id="NFe{CHAVE_44}">
    <ide><mod>55</mod><serie>1</serie><nNF>1</nNF><dEmi>2026-11-01</dEmi></ide>
    <emit><CNPJ>10000001000190</CNPJ><xNome>&xxe;</xNome></emit>
    <dest><CNPJ>11222333000181</CNPJ><xNome>DESTINO</xNome></dest>
    <total><ICMSTot><vNF>10.00</vNF></ICMSTot></total>
  </infNFe>
</NFe>
"""
    arquivo = _gravar(tmp_path, "xxe.xml", malicioso)

    resultado = NFeXmlParser().parse_file(arquivo)

    assert isinstance(resultado, ErroLeituraXml)
    texto = f"{resultado.motivo} {resultado.arquivo_origem}"
    assert "root:" not in texto
    assert "/etc/passwd" not in texto
    assert "DOCTYPE" in resultado.motivo or "ENTITY" in resultado.motivo


def test_amostra_xmls_dezessete_notas_e_dois_erros() -> None:
    xmls = AMOSTRA / "xmls"
    arquivos = sorted(item.name for item in xmls.glob("*.xml"))
    assert len(arquivos) == 19

    notas, erros = NFeXmlParser().parse_directory(xmls)

    assert len(notas) == 17
    assert len(erros) == 2
    assert [nota.arquivo_origem for nota in notas] == [
        nome for nome in arquivos if nome not in {
            "nfe_9001_corrompida.xml",
            "nfe_9002_invalida_sem_valor.xml",
        }
    ]
    assert {erro.arquivo_origem for erro in erros} == {
        "nfe_9001_corrompida.xml",
        "nfe_9002_invalida_sem_valor.xml",
    }
    nota_1001 = notas[0]
    assert nota_1001.arquivo_origem == "nfe_1001.xml"
    assert nota_1001.valor_total == Decimal("1250.40")
    assert type(nota_1001.valor_total) is Decimal
    assert all(len(nota.chave_acesso) == 44 for nota in notas)
    assert all(nota.emitente_cnpj.isdigit() and len(nota.emitente_cnpj) == 14 for nota in notas)
    nota_1014 = next(nota for nota in notas if nota.numero == 1014)
    assert nota_1014.valor_total == Decimal("1432.10")


def test_financeiro_csv_amostra_dezesseis_lancamentos() -> None:
    lancamentos = FinanceiroParser().parse(AMOSTRA / "financeiro.csv")

    assert len(lancamentos) == 16
    por_id = {item.id_lancamento: item for item in lancamentos}
    assert por_id["FIN-0001"].valor_lancado == Decimal("1250.40")
    assert type(por_id["FIN-0001"].valor_lancado) is Decimal
    assert por_id["FIN-0001"].valor_lancado.as_tuple().exponent == -2
    assert por_id["FIN-0014"].valor_lancado == Decimal("1432.13")
    assert por_id["FIN-0002"].cnpj_emitente == "20000002000198"
    assert por_id["FIN-0001"].chave_nfe is not None
    assert len(por_id["FIN-0001"].chave_nfe or "") == 44
    for identificador in ("FIN-0010", "FIN-0011", "FIN-0012", "FIN-0016"):
        assert por_id[identificador].chave_nfe is None
    assert all(type(item.valor_lancado) is Decimal for item in lancamentos)


def test_financeiro_preserva_zeros_informa_linha_e_le_xlsx(tmp_path: Path) -> None:
    chave_com_zero = "0" + ("1234567890" * 4) + "123"
    assert len(chave_com_zero) == 44

    cabecalho = (
        "id_lancamento;numero_nf;cnpj_emitente;fornecedor;"
        "data_vencimento;valor_lancado;chave_nfe\n"
    )
    linha_ok = (
        f"FIN-Z;10;01234567000195;FORNECEDOR ZERO;01/11/2026;1.250,40;{chave_com_zero}\n"
    )
    csv_ok = tmp_path / "financeiro_ok.csv"
    csv_ok.write_text(cabecalho + linha_ok + "\n", encoding="utf-8-sig")

    lidos = parse_financeiro(csv_ok)
    assert len(lidos) == 1
    assert lidos[0].cnpj_emitente == "01234567000195"
    assert lidos[0].chave_nfe == chave_com_zero
    assert lidos[0].valor_lancado == Decimal("1250.40")
    assert lidos[0].data_vencimento == date(2026, 11, 1)

    csv_ruim = tmp_path / "financeiro_ruim.csv"
    csv_ruim.write_text(cabecalho + linha_ok + "\n" + "FIN-BAD;;;;;;\n", encoding="utf-8-sig")
    with pytest.raises(ValueError, match=r"Linha 4 inválida"):
        FinanceiroParser().parse(csv_ruim)

    planilha = tmp_path / "financeiro.xlsx"
    livro = Workbook()
    aba = livro.active
    assert aba is not None
    aba.append(
        [
            "id_lancamento",
            "numero_nf",
            "cnpj_emitente",
            "fornecedor",
            "data_vencimento",
            "valor_lancado",
            "chave_nfe",
        ]
    )
    aba.append(
        [
            "FIN-X",
            "11",
            "01234567000195",
            "FORNECEDOR XLSX",
            "2026-11-02",
            "10.50",
            chave_com_zero,
        ]
    )
    livro.save(planilha)

    do_xlsx = FinanceiroParser().parse(planilha)
    assert len(do_xlsx) == 1
    assert do_xlsx[0].cnpj_emitente == "01234567000195"
    assert do_xlsx[0].chave_nfe == chave_com_zero
    assert do_xlsx[0].valor_lancado == Decimal("10.50")
    assert type(do_xlsx[0].valor_lancado) is Decimal
