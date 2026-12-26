"""Testes de integração da API FastAPI local do BateNota.
Integration tests for BateNota's local FastAPI API.

Todos os testes isolam entrada, saída e banco SQLite em `tmp_path` via
`app.dependency_overrides[get_settings]`, sem tocar `data/historico.db`
nem `data/output/`.
All tests isolate input, output, and SQLite DB under `tmp_path` using
`app.dependency_overrides[get_settings]`, never touching production files.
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
from src.models.result import ReconciliationStatus

ROOT_DIR: Path = Path(__file__).resolve().parents[1]
SAMPLE_DIR: Path = ROOT_DIR / "data" / "sample"

EXPECTED_TOP_KEYS: set[str] = {
    "lote",
    "executado_em",
    "kpis",
    "arquivos_gerados",
    "pendencias",
}
EXPECTED_KPI_KEYS: set[str] = {
    "total_itens",
    "total_conciliadas",
    "total_divergencia_valor",
    "total_duplicadas_ou_invalidas",
    "total_sem_correspondencia",
    "valor_total_xml",
    "valor_total_financeiro",
    "valor_total_conciliado",
}
EXPECTED_FILE_KEYS: set[str] = {"caminho_excel", "caminho_html"}
EXPECTED_ALERT_KEYS: set[str] = {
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
LGPD_SENSITIVE_FIELDS: set[str] = {"chave_acesso", "cnpj_emitente"}


def _validate_lgpd_payload(payload: dict[str, Any]) -> None:
    """Garante estrutura enxuta do payload n8n e ausência de dados sensíveis.
    Ensures compact n8n payload structure and absence of sensitive fields.
    """
    assert set(payload.keys()) == EXPECTED_TOP_KEYS
    assert set(payload["kpis"].keys()) == EXPECTED_KPI_KEYS
    assert set(payload["arquivos_gerados"].keys()) == EXPECTED_FILE_KEYS

    # Valida formato ISO-8601 e totais monetários serializados como texto Decimal.
    # Validates ISO-8601 format and monetary totals serialized as Decimal strings.
    datetime.fromisoformat(payload["executado_em"])
    for amount_field in (
        "valor_total_xml",
        "valor_total_financeiro",
        "valor_total_conciliado",
    ):
        raw = payload["kpis"][amount_field]
        assert isinstance(raw, str)
        Decimal(raw)

    for item in payload["pendencias"]:
        assert LGPD_SENSITIVE_FIELDS.isdisjoint(item.keys())
        assert set(item.keys()) == EXPECTED_ALERT_KEYS
        assert item["status"] != ReconciliationStatus.CONCILIADA.value


def _assert_no_path_leak(response_text: str, tmp_path: Path) -> None:
    """Confirma que caminhos internos do sistema operacional não vazam na resposta.
    Confirms internal OS paths never leak in API error responses.
    """
    assert str(tmp_path) not in response_text
    assert str(tmp_path.resolve()) not in response_text
    assert str(ROOT_DIR) not in response_text


@pytest.fixture()
def api_client(tmp_path: Path) -> Iterator[TestClient]:
    """Disponibiliza um TestClient isolado com diretórios e SQLite em `tmp_path`.
    Provides an isolated TestClient with directories and SQLite in `tmp_path`.
    """
    cfg = Settings(
        app_env="test",
        log_level="INFO",
        data_sample_dir=SAMPLE_DIR,
        data_input_dir=tmp_path / "input",
        data_output_dir=tmp_path / "output",
        sqlite_db_path=tmp_path / "historico.db",
        value_tolerance=Decimal("0.00"),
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


def test_health_returns_ok_test_env_and_iso_timestamp(
    api_client: TestClient,
) -> None:
    response = api_client.get("/health")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["service"] == "batenota"
    assert data["env"] == "test"

    timestamp = datetime.fromisoformat(data["timestamp"])
    assert timestamp.tzinfo is not None


def test_reconcile_sample_returns_kpis_reports_and_respects_lgpd(
    api_client: TestClient,
    tmp_path: Path,
) -> None:
    response = api_client.post("/conciliar", json={"lote": "sample"})

    assert response.status_code == 200
    payload = response.json()
    _validate_lgpd_payload(payload)

    assert payload["lote"] == "sample"
    kpis = payload["kpis"]
    assert kpis["total_itens"] == 20
    assert kpis["total_conciliadas"] == 13
    assert kpis["total_divergencia_valor"] == 2
    assert kpis["total_duplicadas_ou_invalidas"] == 3
    assert kpis["total_sem_correspondencia"] == 2
    assert len(payload["pendencias"]) == 7

    output_dir = (tmp_path / "output").resolve()
    excel_path = payload["arquivos_gerados"]["caminho_excel"]
    html_path = payload["arquivos_gerados"]["caminho_html"]
    assert isinstance(excel_path, str) and excel_path
    assert isinstance(html_path, str) and html_path

    excel_file = Path(excel_path)
    html_file = Path(html_path)
    assert excel_file.is_file()
    assert html_file.is_file()
    assert excel_file.suffix == ".xlsx"
    assert html_file.suffix == ".html"
    assert excel_file.resolve().is_relative_to(output_dir)
    assert html_file.resolve().is_relative_to(output_dir)


def test_reconcile_sample_without_reports(
    api_client: TestClient,
    tmp_path: Path,
) -> None:
    response = api_client.post(
        "/conciliar",
        json={"lote": "sample", "gerar_relatorios": False},
    )

    assert response.status_code == 200
    payload = response.json()
    _validate_lgpd_payload(payload)

    assert payload["kpis"]["total_conciliadas"] == 13
    assert len(payload["pendencias"]) == 7
    assert payload["arquivos_gerados"]["caminho_excel"] is None
    assert payload["arquivos_gerados"]["caminho_html"] is None

    output_dir = tmp_path / "output"
    assert list(output_dir.iterdir()) == []


def test_reconcile_batch_in_input_dir_and_persist_false(
    api_client: TestClient,
    tmp_path: Path,
) -> None:
    batch_dir = tmp_path / "input" / "lote_valido_01"
    xml_dir = batch_dir / "xmls"
    xml_dir.mkdir(parents=True)
    shutil.copy(SAMPLE_DIR / "xmls" / "nfe_1001.xml", xml_dir / "nfe_1001.xml")
    (batch_dir / "financial.csv").write_text(
        "id_lancamento,chave_nfe,numero_nf,serie,cnpj_emitente,fornecedor,"
        "data_vencimento,valor_lancado\n"
        "FIN-0001,35261110000001000190550010000010011079269199,1001,1,"
        "10000001000190,DISTRIBUIDORA EXEMPLO ALFA LTDA,2026-11-01,1250.40\n",
        encoding="utf-8",
    )

    first = api_client.post(
        "/conciliar",
        json={"lote": "lote_valido_01", "gerar_relatorios": False, "persistir": False},
    )
    second = api_client.post(
        "/conciliar",
        json={"lote": "lote_valido_01", "gerar_relatorios": True, "persistir": False},
    )

    assert first.status_code == 200
    assert second.status_code == 200
    payload = second.json()
    _validate_lgpd_payload(payload)
    assert payload["lote"] == "lote_valido_01"
    assert payload["kpis"]["total_itens"] == 1
    assert payload["kpis"]["total_conciliadas"] == 1
    assert payload["pendencias"] == []

    output_dir = (tmp_path / "output").resolve()
    assert Path(payload["arquivos_gerados"]["caminho_excel"]).resolve().is_relative_to(output_dir)
    assert Path(payload["arquivos_gerados"]["caminho_html"]).resolve().is_relative_to(output_dir)


def test_reconcile_missing_batch_returns_404_without_path_leak(
    api_client: TestClient,
    tmp_path: Path,
) -> None:
    response = api_client.post("/conciliar", json={"lote": "lote_nao_existe"})

    assert response.status_code == 404
    _assert_no_path_leak(response.text, tmp_path)


def test_reconcile_folder_without_sheet_returns_404_without_path_leak(
    api_client: TestClient,
    tmp_path: Path,
) -> None:
    xml_dir = tmp_path / "input" / "lote_sem_financeiro" / "xmls"
    xml_dir.mkdir(parents=True)
    shutil.copy(SAMPLE_DIR / "xmls" / "nfe_1001.xml", xml_dir / "nfe_1001.xml")

    response = api_client.post("/conciliar", json={"lote": "lote_sem_financeiro"})

    assert response.status_code == 404
    _assert_no_path_leak(response.text, tmp_path)


@pytest.mark.parametrize(
    "invalid_batch",
    ["../sample", "../../etc", "a/b", "..\\sample", "", "   "],
)
def test_reconcile_rejects_path_traversal_and_empty_batch(
    api_client: TestClient,
    tmp_path: Path,
    invalid_batch: str,
) -> None:
    response = api_client.post("/conciliar", json={"lote": invalid_batch})

    assert response.status_code in (400, 422)
    _assert_no_path_leak(response.text, tmp_path)


def test_reconcile_rejects_symlink_outside_input_dir(
    api_client: TestClient,
    tmp_path: Path,
) -> None:
    external_target = tmp_path / "fora_de_input"
    shutil.copytree(SAMPLE_DIR, external_target)
    symlink = tmp_path / "input" / "atalho_externo"
    symlink.symlink_to(external_target, target_is_directory=True)

    response = api_client.post("/conciliar", json={"lote": "atalho_externo"})

    assert response.status_code in (400, 422)
    _assert_no_path_leak(response.text, tmp_path)


def test_second_sample_call_flags_historical_duplicates(
    api_client: TestClient,
) -> None:
    first = api_client.post(
        "/conciliar",
        json={"lote": "sample", "gerar_relatorios": False},
    )
    assert first.status_code == 200
    assert first.json()["kpis"]["total_conciliadas"] == 13

    second = api_client.post(
        "/conciliar",
        json={"lote": "sample", "gerar_relatorios": False},
    )
    assert second.status_code == 200
    payload = second.json()
    _validate_lgpd_payload(payload)

    kpis = payload["kpis"]
    assert kpis["total_conciliadas"] == 0
    assert kpis["total_duplicadas_ou_invalidas"] == 19

    historical_dups = [
        item
        for item in payload["pendencias"]
        if item["status"] == ReconciliationStatus.DUPLICADA_OU_INVALIDA.value
        and item["origem"] == "APENAS_XML"
    ]
    assert len(historical_dups) == 17
    assert all(
        "já processada no lote 'sample'" in item["motivo"]
        for item in historical_dups
    )
