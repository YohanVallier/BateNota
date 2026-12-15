"""Gerador de massa de dados 100% sintética (NF-e modelo 55 + financeiro.csv).

Objetivo:
- Criar um lote realista em `data/sample/` sem expor nenhum dado real (LGPD).
- Plantar propositalmente todos os 4 cenários de conciliação do BateNota para
  testes automatizados e demonstrações comerciais de portfólio.

Execução (a partir da raiz `batenota/` com `.venv` ativo):
    python3 -m scripts.gerar_dados_sinteticos
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from xml.sax.saxutils import escape

from src.config import settings, setup_logging

logger = setup_logging(settings.log_level)

# Namespace oficial da NF-e 4.00 (padrão nacional SEFAZ)
NFE_NAMESPACE = "http://www.portalfiscal.inf.br/nfe"

# Empresa destinatária fictícia (o "cliente" do escritório contábil / BPO)
DEST_RAZAO_SOCIAL = "COMERCIO EXEMPLO HORIZONTE LTDA"
DEST_CNPJ_BASE = "112223330001"  # 12 dígitos fictícios; DV calculado abaixo


@dataclass(frozen=True)
class NotaSinteticaSpec:
    """Especificação de uma nota sintética usada para montar o XML e o CSV."""

    numero: int
    serie: int
    data_emissao: str  # YYYY-MM-DD
    emitente_cnpj: str  # 14 dígitos
    emitente_nome: str
    valor_xml: Decimal
    nome_arquivo: str
    incluir_no_csv: bool = True
    valor_csv: Decimal | None = None
    incluir_chave_no_csv: bool = True
    formatar_cnpj_csv: bool = False
    duplicar_arquivo_como: str | None = None
    cenario: str = "CONCILIADA"


def calcular_cnpj_ficticio(base_12_digitos: str) -> str:
    """Calcula dígitos verificadores válidos para uma base fictícia de 12 dígitos."""
    if len(base_12_digitos) != 12 or not base_12_digitos.isdigit():
        raise ValueError(f"Base de CNPJ inválida: '{base_12_digitos}'.")

    def _calc_dv(digitos: str, pesos: list[int]) -> str:
        soma = sum(int(d) * p for d, p in zip(digitos, pesos))
        resto = soma % 11
        return "0" if resto < 2 else str(11 - resto)

    pesos_1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    dv1 = _calc_dv(base_12_digitos, pesos_1)
    pesos_2 = [6] + pesos_1
    dv2 = _calc_dv(base_12_digitos + dv1, pesos_2)
    return base_12_digitos + dv1 + dv2


def formatar_cnpj(cnpj_14: str) -> str:
    """Formata 14 dígitos em XX.XXX.XXX/XXXX-XX para simular planilhas reais."""
    return (
        f"{cnpj_14[:2]}.{cnpj_14[2:5]}.{cnpj_14[5:8]}/"
        f"{cnpj_14[8:12]}-{cnpj_14[12:]}"
    )


def gerar_chave_nfe(
    cnpj_emitente: str,
    numero: int,
    serie: int,
    aamm: str = "2611",
    codigo_uf: str = "35",
) -> str:
    """Monta uma chave de acesso NF-e de 44 dígitos (modelo 55) com DV módulo 11."""
    modelo = "55"
    tipo_emissao = "1"
    codigo_numerico = f"{(numero * 7919) % 100_000_000:08d}"
    chave_43 = (
        f"{codigo_uf}{aamm}{cnpj_emitente}{modelo}"
        f"{serie:03d}{numero:09d}{tipo_emissao}{codigo_numerico}"
    )
    if len(chave_43) != 43:
        raise ValueError(f"Chave parcial com tamanho inesperado: {len(chave_43)}")

    # Cálculo oficial do dígito verificador (módulo 11, pesos 2..9 da direita p/ esquerda)
    soma = 0
    peso = 2
    for digito in reversed(chave_43):
        soma += int(digito) * peso
        peso = 2 if peso == 9 else peso + 1

    resto = soma % 11
    dv = 0 if resto in (0, 1) else (11 - resto)
    return f"{chave_43}{dv}"


def montar_xml_nfe(
    spec: NotaSinteticaSpec,
    chave_44: str,
    dest_cnpj: str,
) -> str:
    """Renderiza um XML NF-e 4.00 (modelo 55) bem-formado e 100% sintético."""
    emit_nome_xml = escape(spec.emitente_nome)
    dest_nome_xml = escape(DEST_RAZAO_SOCIAL)
    valor_fmt = f"{spec.valor_xml:.2f}"
    dh_emi = f"{spec.data_emissao}T10:30:00-03:00"

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<nfeProc xmlns="{NFE_NAMESPACE}" versao="4.00">
  <NFe xmlns="{NFE_NAMESPACE}">
    <infNFe Id="NFe{chave_44}" versao="4.00">
      <ide>
        <cUF>35</cUF>
        <cNF>{chave_44[35:43]}</cNF>
        <natOp>VENDA DE MERCADORIA SINTETICA</natOp>
        <mod>55</mod>
        <serie>{spec.serie}</serie>
        <nNF>{spec.numero}</nNF>
        <dhEmi>{dh_emi}</dhEmi>
        <tpNF>1</tpNF>
      </ide>
      <emit>
        <CNPJ>{spec.emitente_cnpj}</CNPJ>
        <xNome>{emit_nome_xml}</xNome>
      </emit>
      <dest>
        <CNPJ>{dest_cnpj}</CNPJ>
        <xNome>{dest_nome_xml}</xNome>
      </dest>
      <total>
        <ICMSTot>
          <vProd>{valor_fmt}</vProd>
          <vNF>{valor_fmt}</vNF>
        </ICMSTot>
      </total>
    </infNFe>
  </NFe>
  <protNFe versao="4.00">
    <infProt>
      <chNFe>{chave_44}</chNFe>
      <cStat>100</cStat>
      <xMotivo>Autorizado o uso da NF-e (DADO SINTETICO DE TESTE)</xMotivo>
    </infProt>
  </protNFe>
</nfeProc>
"""


def montar_xml_corrompido() -> str:
    """Retorna um XML truncado no meio para testar resiliência do parser."""
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<nfeProc xmlns="{NFE_NAMESPACE}" versao="4.00">\n'
        "  <NFe>\n"
        '    <infNFe Id="NFe99999999999999999999999999999999999999999999">\n'
        "      <ide><mod>55</mod><nNF>9001</nNF>\n"
        "<!-- ARQUIVO TRUNCADO PROPOSITALMENTE PARA TESTE DE RESILIENCIA -->"
    )


def montar_xml_incompleto_sem_valor(cnpj_emitente: str, dest_cnpj: str) -> str:
    """Retorna XML bem-formado, porém sem a tag obrigatória <vNF>."""
    chave_44 = gerar_chave_nfe(cnpj_emitente, numero=9002, serie=1)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<nfeProc xmlns="{NFE_NAMESPACE}" versao="4.00">
  <NFe xmlns="{NFE_NAMESPACE}">
    <infNFe Id="NFe{chave_44}" versao="4.00">
      <ide>
        <mod>55</mod>
        <serie>1</serie>
        <nNF>9002</nNF>
        <dhEmi>2026-11-22T14:00:00-03:00</dhEmi>
      </ide>
      <emit>
        <CNPJ>{cnpj_emitente}</CNPJ>
        <xNome>FORNECEDOR EXEMPLO INCOMPLETO LTDA</xNome>
      </emit>
      <dest>
        <CNPJ>{dest_cnpj}</CNPJ>
        <xNome>{escape(DEST_RAZAO_SOCIAL)}</xNome>
      </dest>
      <total>
        <ICMSTot>
          <vProd>500.00</vProd>
        </ICMSTot>
      </total>
    </infNFe>
  </NFe>
</nfeProc>
"""


def construir_especificacoes() -> list[NotaSinteticaSpec]:
    """Define os cenários sintéticos do lote de demonstração do BateNota."""
    fornecedores = [
        (calcular_cnpj_ficticio("100000010001"), "DISTRIBUIDORA EXEMPLO ALFA LTDA"),
        (calcular_cnpj_ficticio("200000020001"), "PAPELARIA SINTETICA BETA S/A"),
        (calcular_cnpj_ficticio("300000030001"), "SUPRIMENTOS FICTICIOS GAMA LTDA"),
        (calcular_cnpj_ficticio("400000040001"), "TECNOLOGIA EXEMPLO DELTA LTDA"),
        (calcular_cnpj_ficticio("500000050001"), "ATACADO SINTETICO EPSILON LTDA"),
    ]

    specs: list[NotaSinteticaSpec] = []

    # 1) 12 notas CONCILIADAS (NF 1001..1012)
    #    Notas 1010..1012 ficam sem chave_nfe no CSV para testar cruzamento por CNPJ + número
    valores_conciliadas = [
        "1250.40", "450.30", "3120.00", "789.90",
        "1540.75", "220.00", "980.15", "4100.50",
        "615.80", "1340.00", "875.25", "2190.60",
    ]
    for idx, valor_str in enumerate(valores_conciliadas, start=1):
        numero = 1000 + idx
        cnpj, nome = fornecedores[(idx - 1) % len(fornecedores)]
        specs.append(
            NotaSinteticaSpec(
                numero=numero,
                serie=1,
                data_emissao=f"2026-11-{idx:02d}",
                emitente_cnpj=cnpj,
                emitente_nome=nome,
                valor_xml=Decimal(valor_str),
                nome_arquivo=f"nfe_{numero}.xml",
                incluir_chave_no_csv=(idx <= 9),
                formatar_cnpj_csv=(idx % 2 == 0),
                cenario="CONCILIADA",
            )
        )

    # 2) 2 notas com DIVERGÊNCIA DE VALOR (NF 1013: R$ 5,00 | NF 1014: R$ 0,03)
    specs.append(
        NotaSinteticaSpec(
            numero=1013,
            serie=1,
            data_emissao="2026-11-15",
            emitente_cnpj=fornecedores[3][0],
            emitente_nome=fornecedores[3][1],
            valor_xml=Decimal("890.50"),
            valor_csv=Decimal("895.50"),
            nome_arquivo="nfe_1013_divergencia_reais.xml",
            formatar_cnpj_csv=True,
            cenario="DIVERGENCIA_VALOR",
        )
    )
    specs.append(
        NotaSinteticaSpec(
            numero=1014,
            serie=1,
            data_emissao="2026-11-16",
            emitente_cnpj=fornecedores[0][0],
            emitente_nome=fornecedores[0][1],
            valor_xml=Decimal("1432.10"),
            valor_csv=Decimal("1432.13"),
            nome_arquivo="nfe_1014_divergencia_centavos.xml",
            cenario="DIVERGENCIA_VALOR",
        )
    )

    # 3) 1 nota DUPLICADA dentro do mesmo lote (NF 1015: dois XMLs com a mesma chave)
    specs.append(
        NotaSinteticaSpec(
            numero=1015,
            serie=1,
            data_emissao="2026-11-18",
            emitente_cnpj=fornecedores[2][0],
            emitente_nome=fornecedores[2][1],
            valor_xml=Decimal("760.00"),
            nome_arquivo="nfe_1015_original.xml",
            duplicar_arquivo_como="nfe_1015_duplicada.xml",
            cenario="DUPLICADA_NO_LOTE",
        )
    )

    # 4) 1 XML válido SEM CORRESPONDÊNCIA no financeiro.csv (NF 1016)
    specs.append(
        NotaSinteticaSpec(
            numero=1016,
            serie=1,
            data_emissao="2026-11-20",
            emitente_cnpj=fornecedores[4][0],
            emitente_nome=fornecedores[4][1],
            valor_xml=Decimal("1980.00"),
            nome_arquivo="nfe_1016_sem_lancamento.xml",
            incluir_no_csv=False,
            cenario="SEM_CORRESPONDENCIA_XML",
        )
    )

    return specs


def gerar_base_sintetica(sample_dir: Path | None = None) -> dict[str, int]:
    """Gera os XMLs sintéticos e o arquivo `financeiro.csv` em `data/sample/`."""
    destino = sample_dir if sample_dir is not None else settings.data_sample_dir
    xmls_dir = destino / "xmls"
    csv_path = destino / "financeiro.csv"

    try:
        xmls_dir.mkdir(parents=True, exist_ok=True)
        # Remove XMLs antigos do diretório sintético para manter execução idempotente
        for antigo in xmls_dir.glob("*.xml"):
            antigo.unlink()

        dest_cnpj = calcular_cnpj_ficticio(DEST_CNPJ_BASE)
        specs = construir_especificacoes()

        linhas_csv: list[dict[str, str]] = []
        total_xmls = 0
        seq_fin = 1

        for spec in specs:
            chave_44 = gerar_chave_nfe(
                cnpj_emitente=spec.emitente_cnpj,
                numero=spec.numero,
                serie=spec.serie,
            )
            conteudo_xml = montar_xml_nfe(spec, chave_44, dest_cnpj)

            (xmls_dir / spec.nome_arquivo).write_text(conteudo_xml, encoding="utf-8")
            total_xmls += 1

            # Se o cenário prevê duplicidade no mesmo lote, grava o segundo XML idêntico
            if spec.duplicar_arquivo_como:
                (xmls_dir / spec.duplicar_arquivo_como).write_text(
                    conteudo_xml, encoding="utf-8"
                )
                total_xmls += 1

            if spec.incluir_no_csv:
                valor_fin = spec.valor_csv if spec.valor_csv is not None else spec.valor_xml
                cnpj_csv = (
                    formatar_cnpj(spec.emitente_cnpj)
                    if spec.formatar_cnpj_csv
                    else spec.emitente_cnpj
                )
                linhas_csv.append(
                    {
                        "id_lancamento": f"FIN-{seq_fin:04d}",
                        "chave_nfe": chave_44 if spec.incluir_chave_no_csv else "",
                        "numero_nf": str(spec.numero),
                        "serie": str(spec.serie),
                        "cnpj_emitente": cnpj_csv,
                        "fornecedor": spec.emitente_nome,
                        "data_vencimento": spec.data_emissao,
                        "valor_lancado": f"{valor_fin:.2f}",
                    }
                )
                seq_fin += 1

        # 5) 2 XMLs inválidos (1 corrompido + 1 sem tag obrigatória <vNF>)
        (xmls_dir / "nfe_9001_corrompida.xml").write_text(
            montar_xml_corrompido(), encoding="utf-8"
        )
        total_xmls += 1

        cnpj_incompleto = calcular_cnpj_ficticio("600000060001")
        (xmls_dir / "nfe_9002_invalida_sem_valor.xml").write_text(
            montar_xml_incompleto_sem_valor(cnpj_incompleto, dest_cnpj),
            encoding="utf-8",
        )
        total_xmls += 1

        # 6) 1 lançamento financeiro SEM XML correspondente (NF 1017)
        cnpj_orfao = calcular_cnpj_ficticio("700000070001")
        linhas_csv.append(
            {
                "id_lancamento": f"FIN-{seq_fin:04d}",
                "chave_nfe": "",
                "numero_nf": "1017",
                "serie": "1",
                "cnpj_emitente": formatar_cnpj(cnpj_orfao),
                "fornecedor": "SERVICOS LOGISTICOS EXEMPLO ZETA LTDA",
                "data_vencimento": "2026-11-25",
                "valor_lancado": "620.00",
            }
        )

        fieldnames = [
            "id_lancamento",
            "chave_nfe",
            "numero_nf",
            "serie",
            "cnpj_emitente",
            "fornecedor",
            "data_vencimento",
            "valor_lancado",
        ]
        with csv_path.open("w", encoding="utf-8", newline="") as csvfile:
            writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(linhas_csv)

    except OSError as exc:
        logger.exception("Falha de escrita ao gerar base sintética em %s", destino)
        raise RuntimeError(f"Erro ao gravar arquivos sintéticos: {exc}") from exc

    resumo = {
        "total_xmls": total_xmls,
        "total_lancamentos_csv": len(linhas_csv),
    }
    logger.info(
        "Base sintética gerada em %s | XMLs: %d | Lançamentos CSV: %d",
        destino,
        resumo["total_xmls"],
        resumo["total_lancamentos_csv"],
    )
    return resumo


if __name__ == "__main__":
    gerar_base_sintetica()
