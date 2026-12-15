"""Testes do motor de conciliação. O histórico fica só em SQLite ``:memory:``."""

from __future__ import annotations

import shutil
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from src.models.financeiro import LancamentoFinanceiro
from src.models.nfe import ErroLeituraXml, NotaFiscal
from src.models.resultado import StatusConciliacao
from src.services import ConciliadorService
from src.storage.sqlite_repo import SqliteRepository

RAIZ = Path(__file__).resolve().parents[1]
AMOSTRA = RAIZ / "data" / "sample"

CNPJ_A = "10000001000190"
CNPJ_B = "20000002000198"
CNPJ_DEST = "11222333000181"
CHAVE_A = "1" * 44
CHAVE_B = "2" * 44
CHAVE_C = "3" * 44


def _nota(**alteracoes: object) -> NotaFiscal:
    dados: dict[str, object] = {
        "chave_acesso": CHAVE_A,
        "numero": 1001,
        "serie": 1,
        "data_emissao": date(2026, 11, 1),
        "emitente_cnpj": CNPJ_A,
        "emitente_nome": "FORNECEDOR EXEMPLO",
        "destinatario_cnpj": CNPJ_DEST,
        "destinatario_nome": "DESTINATARIO EXEMPLO",
        "valor_total": Decimal("100.00"),
        "arquivo_origem": "nfe_1001.xml",
    }
    dados.update(alteracoes)
    return NotaFiscal(**dados)


def _lancamento(**alteracoes: object) -> LancamentoFinanceiro:
    dados: dict[str, object] = {
        "id_lancamento": "FIN-0001",
        "chave_nfe": CHAVE_A,
        "numero_nf": 1001,
        "serie": 1,
        "cnpj_emitente": CNPJ_A,
        "fornecedor": "FORNECEDOR EXEMPLO",
        "data_vencimento": date(2026, 11, 1),
        "valor_lancado": Decimal("100.00"),
    }
    dados.update(alteracoes)
    return LancamentoFinanceiro(**dados)


def _servico(
    repo: SqliteRepository,
    tolerancia: str = "0.00",
) -> ConciliadorService:
    return ConciliadorService(repo, tolerancia_valor=Decimal(tolerancia))


def test_amostra_tolerancia_zero_contagens() -> None:
    with SqliteRepository(":memory:") as repo:
        resumo = _servico(repo).processar_diretorio("lote-amostra", AMOSTRA)

    assert resumo.total_itens == 20
    assert resumo.total_conciliadas == 13
    assert resumo.total_divergencia_valor == 2
    assert resumo.total_duplicadas_ou_invalidas == 3
    assert resumo.total_sem_correspondencia == 2
    assert (
        resumo.total_conciliadas
        + resumo.total_divergencia_valor
        + resumo.total_duplicadas_ou_invalidas
        + resumo.total_sem_correspondencia
    ) == resumo.total_itens
    assert type(resumo.valor_total_xml) is Decimal
    assert type(resumo.valor_total_financeiro) is Decimal
    assert type(resumo.valor_total_conciliado) is Decimal

    invalidos = {
        item.arquivo_xml
        for item in resumo.itens
        if item.origem == "XML_INVALIDO"
    }
    assert invalidos == {
        "nfe_9001_corrompida.xml",
        "nfe_9002_invalida_sem_valor.xml",
    }
    assert all(
        item.status == StatusConciliacao.DUPLICADA_OU_INVALIDA
        for item in resumo.itens
        if item.origem == "XML_INVALIDO"
    )

    itens_1015 = [item for item in resumo.itens if item.numero_nf == 1015]
    assert sorted(item.status for item in itens_1015) == [
        StatusConciliacao.CONCILIADA,
        StatusConciliacao.DUPLICADA_OU_INVALIDA,
    ]
    duplicada = next(
        item
        for item in itens_1015
        if item.status == StatusConciliacao.DUPLICADA_OU_INVALIDA
    )
    assert duplicada.origem == "APENAS_XML"
    assert duplicada.id_lancamento is None
    assert "duplicada neste lote" in duplicada.motivo

    sem_xml = next(item for item in resumo.itens if item.numero_nf == 1016)
    assert sem_xml.status == StatusConciliacao.SEM_CORRESPONDENCIA
    assert sem_xml.origem == "APENAS_XML"

    sem_fin = next(item for item in resumo.itens if item.numero_nf == 1017)
    assert sem_fin.status == StatusConciliacao.SEM_CORRESPONDENCIA
    assert sem_fin.origem == "APENAS_FINANCEIRO"
    assert sem_fin.id_lancamento == "FIN-0016"

    # 1010..1012 não trazem chave_nfe no CSV: o cruzamento é pela chave composta.
    nota_1010 = next(item for item in resumo.itens if item.numero_nf == 1010)
    assert nota_1010.status == StatusConciliacao.CONCILIADA
    assert nota_1010.origem == "XML_E_FINANCEIRO"


def test_nf_1014_divergencia_de_tres_centavos_respeita_tolerancia() -> None:
    with SqliteRepository(":memory:") as repo:
        estrita = _servico(repo, "0.00").processar_diretorio(
            "lote-tol-zero",
            AMOSTRA,
            persistir=False,
        )
        folgada = _servico(repo, "0.05").processar_diretorio(
            "lote-tol-cinco",
            AMOSTRA,
            persistir=False,
        )

    item_zero = next(item for item in estrita.itens if item.numero_nf == 1014)
    assert item_zero.status == StatusConciliacao.DIVERGENCIA_VALOR
    assert item_zero.origem == "XML_E_FINANCEIRO"
    assert item_zero.diferenca_valor == Decimal("-0.03")
    assert "-0.03" in item_zero.motivo

    item_folgado = next(item for item in folgada.itens if item.numero_nf == 1014)
    assert item_folgado.status == StatusConciliacao.CONCILIADA
    assert item_folgado.diferenca_valor == Decimal("-0.03")
    assert folgada.total_conciliadas == 14
    assert folgada.total_divergencia_valor == 1

    item_1013 = next(item for item in folgada.itens if item.numero_nf == 1013)
    assert item_1013.status == StatusConciliacao.DIVERGENCIA_VALOR
    assert item_1013.diferenca_valor == Decimal("-5.00")


def test_segunda_execucao_acusa_duplicidade_historica() -> None:
    with SqliteRepository(":memory:") as repo:
        servico = _servico(repo)
        primeiro = servico.processar_diretorio("lote-1", AMOSTRA)
        segundo = servico.processar_diretorio("lote-2", AMOSTRA)
        chave_1001 = next(
            item.chave_acesso
            for item in primeiro.itens
            if item.numero_nf == 1001 and item.origem == "XML_E_FINANCEIRO"
        )
        assert chave_1001 is not None
        gravadas = repo.buscar_chaves_existentes([chave_1001])

    assert primeiro.total_conciliadas == 13
    assert gravadas[chave_1001]["primeiro_lote"] == "lote-1"

    repetida = next(
        item
        for item in segundo.itens
        if item.numero_nf == 1001 and item.origem == "APENAS_XML"
    )
    assert repetida.status == StatusConciliacao.DUPLICADA_OU_INVALIDA
    assert repetida.id_lancamento is None
    assert "lote-1" in repetida.motivo
    assert primeiro.executado_em.isoformat() in repetida.motivo

    lancamento = next(item for item in segundo.itens if item.id_lancamento == "FIN-0001")
    assert lancamento.status == StatusConciliacao.SEM_CORRESPONDENCIA
    assert lancamento.origem == "APENAS_FINANCEIRO"
    assert segundo.total_conciliadas == 0


@pytest.mark.parametrize("chave_nfe", [None, ""])
def test_match_por_chave_composta_quando_chave_nfe_ausente(chave_nfe: str | None) -> None:
    nota = _nota(
        chave_acesso=CHAVE_B,
        numero=2001,
        serie=2,
        emitente_cnpj=CNPJ_B,
        valor_total=Decimal("50.00"),
        arquivo_origem="nfe_2001.xml",
    )
    lancamento = _lancamento(
        id_lancamento="FIN-COMP",
        chave_nfe=chave_nfe,
        numero_nf=2001,
        serie=2,
        cnpj_emitente=CNPJ_B,
        valor_lancado=Decimal("50.00"),
    )

    with SqliteRepository(":memory:") as repo:
        resumo = _servico(repo).conciliar("lote-composta", [nota], [], [lancamento])

    assert resumo.total_itens == 1
    assert resumo.total_conciliadas == 1
    item = resumo.itens[0]
    assert item.status == StatusConciliacao.CONCILIADA
    assert item.origem == "XML_E_FINANCEIRO"
    assert item.id_lancamento == "FIN-COMP"
    assert item.chave_acesso == CHAVE_B
    assert item.diferenca_valor == Decimal("0.00")
    assert type(item.diferenca_valor) is Decimal


def test_sem_correspondencia_nos_dois_lados_e_xml_invalido() -> None:
    nota = _nota(arquivo_origem="so_xml.xml", numero=3001, chave_acesso=CHAVE_A)
    lancamento = _lancamento(
        id_lancamento="FIN-ORFAO",
        chave_nfe=None,
        numero_nf=3002,
        serie=1,
        cnpj_emitente=CNPJ_B,
        valor_lancado=Decimal("80.00"),
    )
    erro = ErroLeituraXml(
        arquivo_origem="quebrado.xml",
        motivo="XML malformado ou truncado: teste isolado",
        chave_acesso=None,
    )

    with SqliteRepository(":memory:") as repo:
        resumo = _servico(repo).conciliar("lote-orfao", [nota], [erro], [lancamento])

    assert resumo.total_itens == 3
    assert resumo.total_sem_correspondencia == 2
    assert resumo.total_duplicadas_ou_invalidas == 1
    assert resumo.total_conciliadas == 0

    por_origem = {item.origem: item for item in resumo.itens}
    invalido = por_origem["XML_INVALIDO"]
    assert invalido.status == StatusConciliacao.DUPLICADA_OU_INVALIDA
    assert invalido.arquivo_xml == "quebrado.xml"
    assert "malformado" in invalido.motivo

    apenas_xml = por_origem["APENAS_XML"]
    assert apenas_xml.status == StatusConciliacao.SEM_CORRESPONDENCIA
    assert apenas_xml.arquivo_xml == "so_xml.xml"
    assert apenas_xml.valor_xml == Decimal("100.00")
    assert apenas_xml.valor_financeiro is None

    apenas_fin = por_origem["APENAS_FINANCEIRO"]
    assert apenas_fin.status == StatusConciliacao.SEM_CORRESPONDENCIA
    assert apenas_fin.id_lancamento == "FIN-ORFAO"
    assert apenas_fin.numero_nf == 3002
    assert apenas_fin.valor_financeiro == Decimal("80.00")
    assert apenas_fin.arquivo_xml is None


def test_chave_de_acesso_tem_prioridade_sobre_chave_composta() -> None:
    nota = _nota(
        chave_acesso=CHAVE_C,
        numero=3001,
        arquivo_origem="nfe_3001.xml",
        valor_total=Decimal("80.00"),
    )
    # Listado primeiro de propósito: a composta não pode ganhar da chave.
    pela_composta = _lancamento(
        id_lancamento="FIN-COMPOSTA",
        chave_nfe=CHAVE_B,
        numero_nf=3001,
        serie=1,
        cnpj_emitente=CNPJ_A,
        valor_lancado=Decimal("1.00"),
    )
    pela_chave = _lancamento(
        id_lancamento="FIN-CHAVE",
        chave_nfe=CHAVE_C,
        numero_nf=9999,
        serie=9,
        cnpj_emitente=CNPJ_B,
        valor_lancado=Decimal("80.00"),
    )

    with SqliteRepository(":memory:") as repo:
        resumo = _servico(repo).conciliar(
            "lote-prio",
            [nota],
            [],
            [pela_composta, pela_chave],
        )

    conciliada = next(
        item for item in resumo.itens if item.status == StatusConciliacao.CONCILIADA
    )
    assert conciliada.id_lancamento == "FIN-CHAVE"
    orfao = next(item for item in resumo.itens if item.origem == "APENAS_FINANCEIRO")
    assert orfao.id_lancamento == "FIN-COMPOSTA"


def test_duplicata_no_lote_nao_consome_segundo_lancamento() -> None:
    primeira = _nota(arquivo_origem="b.xml")
    segunda = _nota(arquivo_origem="a.xml")
    lancamentos = [
        _lancamento(id_lancamento="FIN-1"),
        _lancamento(id_lancamento="FIN-2"),
    ]

    with SqliteRepository(":memory:") as repo:
        resumo = _servico(repo).conciliar("lote-dup", [primeira, segunda], [], lancamentos)

    assert resumo.total_conciliadas == 1
    assert resumo.total_duplicadas_ou_invalidas == 1
    assert resumo.total_sem_correspondencia == 1
    conciliada = next(
        item for item in resumo.itens if item.status == StatusConciliacao.CONCILIADA
    )
    duplicada = next(
        item
        for item in resumo.itens
        if item.status == StatusConciliacao.DUPLICADA_OU_INVALIDA
    )
    assert conciliada.arquivo_xml == "a.xml"
    assert duplicada.arquivo_xml == "b.xml"
    assert duplicada.origem == "APENAS_XML"
    assert "a.xml" in duplicada.motivo
    assert duplicada.id_lancamento is None
    orfao = next(item for item in resumo.itens if item.origem == "APENAS_FINANCEIRO")
    assert orfao.id_lancamento == "FIN-2"


def test_persistir_false_nao_grava_chave_no_historico() -> None:
    nota = _nota()
    lancamento = _lancamento()
    with SqliteRepository(":memory:") as repo:
        servico = _servico(repo)
        servico.conciliar("lote-a", [nota], [], [lancamento], persistir=False)
        segundo = servico.conciliar("lote-b", [nota], [], [lancamento], persistir=False)

    assert segundo.total_conciliadas == 1
    assert segundo.total_duplicadas_ou_invalidas == 0


def test_tolerancia_exata_conciliada_e_um_centavo_acima_diverge() -> None:
    nota = _nota(valor_total=Decimal("10.05"), chave_acesso=CHAVE_A)
    no_limite = _lancamento(valor_lancado=Decimal("10.00"), chave_nfe=CHAVE_A)
    acima = _nota(
        valor_total=Decimal("10.06"),
        chave_acesso=CHAVE_B,
        numero=1002,
        arquivo_origem="nfe_1002.xml",
    )
    lancamento_acima = _lancamento(
        id_lancamento="FIN-2",
        chave_nfe=CHAVE_B,
        numero_nf=1002,
        valor_lancado=Decimal("10.00"),
    )

    with SqliteRepository(":memory:") as repo:
        resumo = _servico(repo, "0.05").conciliar(
            "lote-limite",
            [nota, acima],
            [],
            [no_limite, lancamento_acima],
            persistir=False,
        )

    por_numero = {item.numero_nf: item for item in resumo.itens}
    assert por_numero[1001].status == StatusConciliacao.CONCILIADA
    assert por_numero[1001].diferenca_valor == Decimal("0.05")
    assert por_numero[1002].status == StatusConciliacao.DIVERGENCIA_VALOR
    assert por_numero[1002].diferenca_valor == Decimal("0.06")


def test_tolerancia_rejeita_float_e_valor_negativo() -> None:
    with SqliteRepository(":memory:") as repo:
        with pytest.raises(TypeError):
            ConciliadorService(repo, tolerancia_valor=0.05)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            ConciliadorService(repo, tolerancia_valor=Decimal("-0.01"))


def test_lote_vazio_gera_resumo_zerado() -> None:
    with SqliteRepository(":memory:") as repo:
        resumo = _servico(repo).conciliar("lote-vazio", [], [], [])

    assert resumo.total_itens == 0
    assert resumo.valor_total_conciliado == Decimal("0.00")
    assert resumo.itens == []


def test_processar_diretorio_sem_subpasta_xmls(tmp_path: Path) -> None:
    origem = AMOSTRA / "xmls" / "nfe_1001.xml"
    shutil.copy(origem, tmp_path / "nfe_1001.xml")
    (tmp_path / "contas.csv").write_text(
        "id_lancamento,chave_nfe,numero_nf,serie,cnpj_emitente,fornecedor,"
        "data_vencimento,valor_lancado\n"
        "FIN-0001,35261110000001000190550010000010011079269199,1001,1,"
        "10000001000190,DISTRIBUIDORA EXEMPLO ALFA LTDA,2026-11-01,1250.40\n",
        encoding="utf-8",
    )

    with SqliteRepository(":memory:") as repo:
        resumo = _servico(repo).processar_diretorio("lote-plano", tmp_path)

    assert resumo.total_conciliadas == 1
    assert resumo.total_itens == 1
    assert resumo.itens[0].arquivo_xml == "nfe_1001.xml"
    assert resumo.itens[0].valor_xml == Decimal("1250.40")


def test_processar_diretorio_prioriza_financeiro_csv(tmp_path: Path) -> None:
    xmls = tmp_path / "xmls"
    xmls.mkdir()
    shutil.copy(AMOSTRA / "xmls" / "nfe_1001.xml", xmls / "nfe_1001.xml")
    (tmp_path / "outro.csv").write_text("id_lancamento\n", encoding="utf-8")
    (tmp_path / "financeiro.csv").write_text(
        "id_lancamento,chave_nfe,numero_nf,serie,cnpj_emitente,fornecedor,"
        "data_vencimento,valor_lancado\n"
        "FIN-0001,35261110000001000190550010000010011079269199,1001,1,"
        "10000001000190,DISTRIBUIDORA EXEMPLO ALFA LTDA,2026-11-01,1250.40\n",
        encoding="utf-8",
    )

    with SqliteRepository(":memory:") as repo:
        resumo = _servico(repo).processar_diretorio("lote-csv", tmp_path, persistir=False)

    assert resumo.total_conciliadas == 1


def test_financeiro_ausente_ou_ambiguo_ou_diretorio_inexistente(tmp_path: Path) -> None:
    with SqliteRepository(":memory:") as repo:
        servico = _servico(repo)
        with pytest.raises(FileNotFoundError, match="não encontrado"):
            servico.processar_diretorio("lote", tmp_path / "ausente")

        (tmp_path / "xmls").mkdir()
        with pytest.raises(FileNotFoundError, match="Nenhum arquivo financeiro"):
            servico.processar_diretorio("lote", tmp_path)

        (tmp_path / "a.csv").write_text("x", encoding="utf-8")
        (tmp_path / "b.xlsx").write_text("x", encoding="utf-8")
        with pytest.raises(FileNotFoundError, match="ambíguo"):
            servico.processar_diretorio("lote", tmp_path)
