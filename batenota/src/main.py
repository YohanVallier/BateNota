"""API HTTP local do BateNota para orquestração via n8n e integrações.

Disponibiliza endpoints de verificação de saúde (`GET /health`) e de
conciliação de lotes (`POST /conciliar`), garantindo validação contra path
traversal, injeção de dependências testável e payload aderente à LGPD.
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
from src.services import ConciliadorService
from src.storage.sqlite_repo import SqliteRepository

setup_logging(settings.log_level)
logger = logging.getLogger("batenota.api")

# Aceita apenas letras, números, underscore e hífen no identificador do lote.
_REGEX_LOTE = re.compile(r"\A[A-Za-z0-9_-]+\Z")

app = FastAPI(title="BateNota API", version="1.0.0")


def get_settings() -> Settings:
    """Fornece as configurações ativas da aplicação."""
    return settings


def get_output_dir(cfg: Settings = Depends(get_settings)) -> Path:
    """Fornece o diretório de saída para os relatórios gerados."""
    return cfg.data_output_dir


def get_repo(cfg: Settings = Depends(get_settings)) -> Iterator[SqliteRepository]:
    """Abre o repositório SQLite da execução e fecha ao término da requisição."""
    repo = SqliteRepository(cfg.sqlite_db_path)
    try:
        yield repo
    finally:
        repo.close()


class ConciliarRequest(BaseModel):
    """Contrato de entrada do endpoint `POST /conciliar`."""

    model_config = ConfigDict(str_strip_whitespace=True)

    lote: str = Field(
        ...,
        min_length=1,
        description="Identificador seguro do lote (apenas letras, números, '_' e '-').",
    )
    gerar_relatorios: bool = True
    persistir: bool = True

    @field_validator("lote")
    @classmethod
    def _validar_lote(cls, valor: str) -> str:
        """Rejeita barras, pontos, espaços e caracteres especiais no nome do lote."""
        if not _REGEX_LOTE.fullmatch(valor):
            raise ValueError(
                "Identificador de lote inválido. Use apenas letras, números, '_' ou '-'."
            )
        return valor


def _resolver_diretorio_lote(lote: str, cfg: Settings) -> Path:
    """Resolve o diretório do lote validando estritamente contra path traversal."""
    if not _REGEX_LOTE.fullmatch(lote):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Identificador de lote inválido. Use apenas letras, números, '_' ou '-'.",
        )

    if lote == "sample":
        return cfg.data_sample_dir.resolve()

    raiz_input = cfg.data_input_dir.resolve()
    pasta_lote = (raiz_input / lote).resolve()
    if not pasta_lote.is_relative_to(raiz_input) or pasta_lote == raiz_input:
        logger.warning(
            "Acesso bloqueado fora do diretório de entrada para o lote '%s'.",
            lote,
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Caminho do lote fora do diretório permitido.",
        )
    return pasta_lote


@app.get("/health")
def health(cfg: Settings = Depends(get_settings)) -> dict[str, str]:
    """Retorna o status operacional da API."""
    return {
        "status": "ok",
        "service": "batenota",
        "env": cfg.app_env,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@app.post("/conciliar")
def conciliar(
    req: ConciliarRequest,
    cfg: Settings = Depends(get_settings),
    output_dir: Path = Depends(get_output_dir),
    repo: SqliteRepository = Depends(get_repo),
) -> dict[str, Any]:
    """Executa a conciliação de um lote e retorna o payload resumido para o n8n."""
    pasta_lote = _resolver_diretorio_lote(req.lote, cfg)
    if not pasta_lote.is_dir():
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
        servico = ConciliadorService(
            repo=repo,
            tolerancia_valor=cfg.tolerancia_valor,
        )
        resumo = servico.processar_diretorio(
            lote=req.lote,
            diretorio_lote=pasta_lote,
            persistir=req.persistir,
        )
        if req.gerar_relatorios:
            output_dir.mkdir(parents=True, exist_ok=True)
            caminho_xlsx = ExcelReporter().gerar(resumo, output_dir=output_dir)
            caminho_html = HtmlReporter().gerar(resumo, output_dir=output_dir)
            resumo = resumo.model_copy(
                update={
                    "caminho_excel": str(caminho_xlsx),
                    "caminho_html": str(caminho_html),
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

    return resumo.to_payload_n8n()


if __name__ == "__main__":
    uvicorn.run(
        "src.main:app",
        host=settings.api_host,
        port=settings.api_port,
        reload=False,
    )
