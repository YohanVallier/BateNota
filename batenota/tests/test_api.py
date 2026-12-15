"""Testes de integração da API FastAPI local do BateNota.

Todos os testes isolam entrada, saída e banco SQLite em ``tmp_path`` via
``app.dependency_overrides[get_settings]``, sem tocar ``data/historico.db``
nem ``data/output/``.
"""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from src.config import Settings
from src.main import app, get_settings
from src.models.resultado import StatusConciliacao

RAIZ: Path = Path(__file__).resolve().parents[1]
AMOSTRA: Path = RAIZ / "data" / "sample"

CHAVES_TOPO_ESPERADAS: set[str] = {
    "lote",
    "executado_em",
    "kpis",
    "arquivos_gerados",
    "pendencias",
}
CHAVES_KPIS_ESPERADAS: set[str] = {
    "total_itens",
    "total_conciliadas",
    "total_divergencia_valor",
    "total_duplicadas_ou_invalidas",
    "total_sem_correspondencia",
    "valor_total_xml",
    "valor_total_financeiro",
    "valor_total_conciliado",
}
CHAVES_ARQUIVOS_ESPERADAS: set[str] = {"caminho_excel", "caminho_html"}
CHAVES_ALERTA_ESPERADAS: set[str] = {
    "status",
    "origem",
    "numero_nf",
    "fornecedor",
    "arquivo_xml",
    "id_lancamento",
    "valor_xml",
    "valor_financeiro",
    "diferenca_valor",
    "motivo",
}
CAMPOS_SENSIVEIS_LGPD: set[str] = {"chave_acesso", "cnpj_emitente"}


def _validar_payload_lgpd(payload: dict[str, Any]) -> None:
    """Garante estrutura enxuta do payload n8n e ausência de dados sensíveis."""
    assert set(payload.keys()) == CHAVES_TOPO_ESPERADAS
    assert set(payload["kpis"].keys()) == CHAVES_KPIS_ESPERADAS
    assert set(payload["arquivos_gerados"].keys()) == CHAVES_ARQUIVOS_ESPERADAS

    # Valida formato ISO-8601 e totais monetários serializados como texto Decimal.
    datetime.fromisoformat(payload["executado_em"])
    for campo_valor in (
        "valor_total_xml",
        "valor_total_financeiro",
        "valor_total_conciliado",
    ):
        bruto = payload["kpis"][campo_valor]
        assert isinstance(bruto, str)
        Decimal(bruto)

    for item in payload["pendencias"]:
        assert CAMPOS_SENSIVEIS_LGPD.isdisjoint(item.keys())
        assert set(item.keys()) == CHAVES_ALERTA_ESPERADAS
        assert item["status"] != StatusConciliacao.CONCILIADA.value


def _assert_sem_vazamento_caminho(texto_resposta: str, tmp_path: Path) -> None:
    """Confirma que caminhos internos do sistema operacional não vazam na resposta."""
    assert str(tmp_path) not in texto_resposta
    assert str(tmp_path.resolve()) not in texto_resposta
    assert str(RAIZ) not in texto_resposta


@pytest.fixture()
def cliente_api(tmp_path: Path) -> Iterator[TestClient]:
    """Disponibiliza um TestClient isolado com diretórios e SQLite em ``tmp_path``."""
    cfg = Settings(
        app_env="test",
        log_level="INFO",
        data_sample_dir=AMOSTRA,
        data_input_dir=tmp_path / "input",
        data_output_dir=tmp_path / "output",
        sqlite_db_path=tmp_path / "historico.db",
        tolerancia_valor=Decimal("0.00"),
        api_host="127.0.0.1",
        api_port=8000,
    )
    cfg.ensure_directories()
    app.dependency_overrides[get_settings] = lambda: cfg
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()


def test_health_retorna_status_ok_env_test_e_timestamp_iso(
    cliente_api: TestClient,
) -> None:
    resposta = cliente_api.get("/health")

    assert resposta.status_code == 200
    dados = resposta.json()
    assert dados["status"] == "ok"
    assert dados["service"] == "batenota"
    assert dados["env"] == "test"

    instante = datetime.fromisoformat(dados["timestamp"])
    assert instante.tzinfo is not None


def test_conciliar_sample_retorna_kpis_relatorios_e_respeita_lgpd(
    cliente_api: TestClient,
    tmp_path: Path,
) -> None:
    resposta = cliente_api.post("/conciliar", json={"lote": "sample"})

    assert resposta.status_code == 200
    payload = resposta.json()
    _validar_payload_lgpd(payload)

    assert payload["lote"] == "sample"
    kpis = payload["kpis"]
    assert kpis["total_itens"] == 20
    assert kpis["total_conciliadas"] == 13
    assert kpis["total_divergencia_valor"] == 2
    assert kpis["total_duplicadas_ou_invalidas"] == 3
    assert kpis["total_sem_correspondencia"] == 2
    assert len(payload["pendencias"]) == 7

    dir_saida = (tmp_path / "output").resolve()
    caminho_excel = payload["arquivos_gerados"]["caminho_excel"]
    caminho_html = payload["arquivos_gerados"]["caminho_html"]
    assert isinstance(caminho_excel, str) and caminho_excel
    assert isinstance(caminho_html, str) and caminho_html

    arquivo_excel = Path(caminho_excel)
    arquivo_html = Path(caminho_html)
    assert arquivo_excel.is_file()
    assert arquivo_html.is_file()
    assert arquivo_excel.suffix == ".xlsx"
    assert arquivo_html.suffix == ".html"
    assert arquivo_excel.resolve().is_relative_to(dir_saida)
    assert arquivo_html.resolve().is_relative_to(dir_saida)


def test_conciliar_sample_sem_gerar_relatorios(
    cliente_api: TestClient,
    tmp_path: Path,
) -> None:
    resposta = cliente_api.post(
        "/conciliar",
        json={"lote": "sample", "gerar_relatorios": False},
    )

    assert resposta.status_code == 200
    payload = resposta.json()
    _validar_payload_lgpd(payload)

    assert payload["kpis"]["total_conciliadas"] == 13
    assert len(payload["pendencias"]) == 7
    assert payload["arquivos_gerados"]["caminho_excel"] is None
    assert payload["arquivos_gerados"]["caminho_html"] is None

    dir_saida = tmp_path / "output"
    assert list(dir_saida.iterdir()) == []


def test_conciliar_lote_em_input_dir_funciona_e_persistir_false_nao_grava(
    cliente_api: TestClient,
    tmp_path: Path,
) -> None:
    pasta_lote = tmp_path / "input" / "lote_valido_01"
    pasta_xmls = pasta_lote / "xmls"
    pasta_xmls.mkdir(parents=True)
    shutil.copy(AMOSTRA / "xmls" / "nfe_1001.xml", pasta_xmls / "nfe_1001.xml")
    (pasta_lote / "financeiro.csv").write_text(
        "id_lancamento,chave_nfe,numero_nf,serie,cnpj_emitente,fornecedor,"
        "data_vencimento,valor_lancado\n"
        "FIN-0001,35261110000001000190550010000010011079269199,1001,1,"
        "10000001000190,DISTRIBUIDORA EXEMPLO ALFA LTDA,2026-11-01,1250.40\n",
        encoding="utf-8",
    )

    primeira = cliente_api.post(
        "/conciliar",
        json={"lote": "lote_valido_01", "gerar_relatorios": False, "persistir": False},
    )
    segunda = cliente_api.post(
        "/conciliar",
        json={"lote": "lote_valido_01", "gerar_relatorios": True, "persistir": False},
    )

    assert primeira.status_code == 200
    assert segunda.status_code == 200
    payload = segunda.json()
    _validar_payload_lgpd(payload)
    assert payload["lote"] == "lote_valido_01"
    assert payload["kpis"]["total_itens"] == 1
    assert payload["kpis"]["total_conciliadas"] == 1
    assert payload["pendencias"] == []

    dir_saida = (tmp_path / "output").resolve()
    assert Path(payload["arquivos_gerados"]["caminho_excel"]).resolve().is_relative_to(dir_saida)
    assert Path(payload["arquivos_gerados"]["caminho_html"]).resolve().is_relative_to(dir_saida)


def test_conciliar_lote_inexistente_retorna_404_sem_vazar_caminho(
    cliente_api: TestClient,
    tmp_path: Path,
) -> None:
    resposta = cliente_api.post("/conciliar", json={"lote": "lote_nao_existe"})

    assert resposta.status_code == 404
    _assert_sem_vazamento_caminho(resposta.text, tmp_path)


def test_conciliar_pasta_sem_planilha_retorna_404_sem_vazar_caminho(
    cliente_api: TestClient,
    tmp_path: Path,
) -> None:
    pasta_xmls = tmp_path / "input" / "lote_sem_financeiro" / "xmls"
    pasta_xmls.mkdir(parents=True)
    shutil.copy(AMOSTRA / "xmls" / "nfe_1001.xml", pasta_xmls / "nfe_1001.xml")

    resposta = cliente_api.post("/conciliar", json={"lote": "lote_sem_financeiro"})

    assert resposta.status_code == 404
    _assert_sem_vazamento_caminho(resposta.text, tmp_path)


@pytest.mark.parametrize(
    "lote_invalido",
    ["../sample", "../../etc", "a/b", "..\\sample", "", "   "],
)
def test_conciliar_rejeita_path_traversal_e_lote_vazio(
    cliente_api: TestClient,
    tmp_path: Path,
    lote_invalido: str,
) -> None:
    resposta = cliente_api.post("/conciliar", json={"lote": lote_invalido})

    assert resposta.status_code in (400, 422)
    _assert_sem_vazamento_caminho(resposta.text, tmp_path)


def test_conciliar_rejeita_symlink_apontando_para_fora_de_input_dir(
    cliente_api: TestClient,
    tmp_path: Path,
) -> None:
    alvo_externo = tmp_path / "fora_de_input"
    shutil.copytree(AMOSTRA, alvo_externo)
    atalho = tmp_path / "input" / "atalho_externo"
    atalho.symlink_to(alvo_externo, target_is_directory=True)

    resposta = cliente_api.post("/conciliar", json={"lote": "atalho_externo"})

    assert resposta.status_code in (400, 422)
    _assert_sem_vazamento_caminho(resposta.text, tmp_path)


def test_segunda_chamada_sample_acusa_duplicidade_historica(
    cliente_api: TestClient,
) -> None:
    primeira = cliente_api.post(
        "/conciliar",
        json={"lote": "sample", "gerar_relatorios": False},
    )
    assert primeira.status_code == 200
    assert primeira.json()["kpis"]["total_conciliadas"] == 13

    segunda = cliente_api.post(
        "/conciliar",
        json={"lote": "sample", "gerar_relatorios": False},
    )
    assert segunda.status_code == 200
    payload = segunda.json()
    _validar_payload_lgpd(payload)

    kpis = payload["kpis"]
    assert kpis["total_conciliadas"] == 0
    assert kpis["total_duplicadas_ou_invalidas"] == 19

    duplicadas_historicas = [
        item
        for item in payload["pendencias"]
        if item["status"] == StatusConciliacao.DUPLICADA_OU_INVALIDA.value
        and item["origem"] == "APENAS_XML"
    ]
    assert len(duplicadas_historicas) == 17
    assert all(
        "já processada no lote 'sample'" in item["motivo"]
        for item in duplicadas_historicas
    )
