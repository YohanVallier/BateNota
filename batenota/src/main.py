"""API HTTP local do BateNota para orquestração via n8n e integrações.
Local HTTP API for BateNota designed for n8n orchestration and integrations.

Disponibiliza endpoints de verificação de saúde (`GET /health`) e de
conciliação de lotes (`POST /conciliar`), garantindo validação contra path
traversal, injeção de dependências testável e payload aderente à LGPD.
Provides health-check (`GET /health`) and batch reconciliation (`POST /conciliar`)
endpoints with path traversal protection, testable DI, and LGPD-compliant payloads.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import Depends, FastAPI, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.config import Settings, settings, setup_logging
from src.reporters import ExcelReporter, HtmlReporter
from src.services import ReconcilerService
from src.storage.sqlite_repo import SqliteRepository

setup_logging(settings.log_level)
logger = logging.getLogger("batenota.api")

# Aceita apenas letras, números, underscore e hífen no identificador do lote.
# Accepts only letters, digits, underscores, and hyphens in the batch ID.
_BATCH_RE = re.compile(r"\A[A-Za-z0-9_-]+\Z")

app = FastAPI(title="BateNota API", version="1.0.0")


def get_settings() -> Settings:
    """Fornece as configurações ativas da aplicação.
    Provides the active application settings.
    """
    return settings


def get_output_dir(cfg: Settings = Depends(get_settings)) -> Path:
    """Fornece o diretório de saída para os relatórios gerados.
    Provides the output directory for generated reports.
    """
    return cfg.data_output_dir


def get_repo(cfg: Settings = Depends(get_settings)) -> Iterator[SqliteRepository]:
    """Abre o repositório SQLite da execução e fecha ao término da requisição.
    Opens the SQLite repository for the request and closes it on exit.
    """
    repo = SqliteRepository(cfg.sqlite_db_path)
    try:
        yield repo
    finally:
        repo.close()


class ReconcileRequest(BaseModel):
    """Contrato de entrada do endpoint `POST /conciliar`.
    Input contract for the `POST /conciliar` endpoint.
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    lote: str = Field(
        ...,
        min_length=1,
        description="Identificador seguro do lote / Safe batch ID ([A-Za-z0-9_-]+).",
    )
    gerar_relatorios: bool = True
    persistir: bool = True

    @field_validator("lote")
    @classmethod
    def _validate_batch(cls, value: str) -> str:
        """Rejeita barras, pontos, espaços e caracteres especiais no nome do lote.
        Rejects slashes, dots, spaces, and special characters in the batch name.
        """
        if not _BATCH_RE.fullmatch(value):
            raise ValueError(
                "Identificador de lote inválido. Use apenas letras, números, '_' ou '-'."
            )
        return value


def _resolve_batch_dir(batch: str, cfg: Settings) -> Path:
    """Resolve o diretório do lote validando estritamente contra path traversal.
    Resolves the batch directory with strict path traversal protection.
    """
    if not _BATCH_RE.fullmatch(batch):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Identificador de lote inválido. Use apenas letras, números, '_' ou '-'.",
        )

    if batch == "sample":
        return cfg.data_sample_dir.resolve()

    input_root = cfg.data_input_dir.resolve()
    batch_dir = (input_root / batch).resolve()
    if not batch_dir.is_relative_to(input_root) or batch_dir == input_root:
        logger.warning(
            "Acesso bloqueado fora do diretório de entrada para o lote '%s'.",
            batch,
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Caminho do lote fora do diretório permitido.",
        )
    return batch_dir


@app.get("/health")
def health(cfg: Settings = Depends(get_settings)) -> dict[str, str]:
    """Retorna o status operacional da API.
    Returns the operational status of the API.
    """
    return {
        "status": "ok",
        "service": "batenota",
        "env": cfg.app_env,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@app.post("/conciliar")
def reconcile_endpoint(
    req: ReconcileRequest,
    cfg: Settings = Depends(get_settings),
    output_dir: Path = Depends(get_output_dir),
    repo: SqliteRepository = Depends(get_repo),
) -> dict[str, Any]:
    """Executa a conciliação de um lote e retorna o payload resumido para o n8n.
    Runs batch reconciliation and returns the compact payload for n8n.
    """
    batch_dir = _resolve_batch_dir(req.lote, cfg)
    if not batch_dir.is_dir():
        logger.warning("Diretório do lote '%s' não encontrado.", req.lote)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Diretório do lote '{req.lote}' não encontrado.",
        )

    logger.info(
        "Iniciando conciliação via API: lote='%s' gerar_relatorios=%s persistir=%s",
        req.lote,
        req.gerar_relatorios,
        req.persistir,
    )

    try:
        service = ReconcilerService(
            repo=repo,
            value_tolerance=cfg.value_tolerance,
        )
        summary = service.process_directory(
            batch=req.lote,
            batch_dir=batch_dir,
            persist=req.persistir,
        )
        if req.gerar_relatorios:
            output_dir.mkdir(parents=True, exist_ok=True)
            xlsx_path = ExcelReporter().generate(summary, output_dir=output_dir)
            html_path = HtmlReporter().generate(summary, output_dir=output_dir)
            summary = summary.model_copy(
                update={
                    "excel_path": str(xlsx_path),
                    "html_path": str(html_path),
                }
            )
    except FileNotFoundError as exc:
        logger.warning(
            "Arquivos obrigatórios não encontrados para o lote '%s': %s",
            req.lote,
            exc,
        )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Lote '{req.lote}' não encontrado ou sem planilha financeira válida.",
        ) from exc
    except ValueError as exc:
        logger.warning(
            "Erro de validação ao conciliar o lote '%s': %s",
            req.lote,
            exc,
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Dados inválidos ao processar o lote '{req.lote}'.",
        ) from exc
    except Exception as exc:
        logger.exception("Erro inesperado ao conciliar o lote '%s'.", req.lote)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Erro interno ao processar a conciliação.",
        ) from exc

    return summary.to_n8n_payload()


if __name__ == "__main__":
    uvicorn.run(
        "src.main:app",
        host=settings.api_host,
        port=settings.api_port,
        reload=False,
    )
