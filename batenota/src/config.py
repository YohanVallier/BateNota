"""Configuração centralizada e setup de logging do BateNota.
Centralized configuration and logging setup for BateNota.

Responsabilidades / Responsibilities:
- Carregar variáveis do arquivo `.env` sem expor segredos no código-fonte.
  Load variables from `.env` without exposing secrets in source code.
- Validar tipos críticos na inicialização (ex.: tolerância monetária em Decimal).
  Validate critical types on startup (e.g., monetary tolerance as Decimal).
- Garantir a existência dos diretórios operacionais antes de rodar lotes.
  Ensure operational directories exist before processing batches.
- Configurar logs padronizados para rastreamento e suporte técnico.
  Configure standardized logs for tracing and technical support.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

from dotenv import load_dotenv

# Raiz do projeto (sobe dois níveis a partir de src/config.py -> batenota/)
# Project root (two levels up from src/config.py -> batenota/)
BASE_DIR: Path = Path(__file__).resolve().parent.parent

# Níveis de log aceitos (evita erro silencioso por digitação incorreta no .env)
# Accepted log levels (prevents silent typos in .env)
VALID_LOG_LEVELS: set[str] = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}


def _parse_decimal(raw_value: str, var_name: str) -> Decimal:
    """Converte string numérica em Decimal não negativo para regras financeiras.
    Converts a numeric string into a non-negative Decimal for financial rules.
    """
    try:
        # Aceita ponto ou vírgula caso o usuário edite o .env no formato BR
        # Accepts dot or comma in case the user edits .env using BR format
        normalized = raw_value.strip().replace(",", ".")
        value = Decimal(normalized)
    except InvalidOperation as exc:
        raise ValueError(
            f"Variável '{var_name}' possui valor monetário inválido: '{raw_value}'."
        ) from exc

    if value < Decimal("0.00"):
        raise ValueError(
            f"Variável '{var_name}' não pode ser negativa: '{raw_value}'."
        )
    return value


def _parse_port(raw_value: str, var_name: str) -> int:
    """Converte e valida uma porta TCP (entre 1 e 65535).
    Converts and validates a TCP port (between 1 and 65535).
    """
    try:
        port = int(raw_value.strip())
    except ValueError as exc:
        raise ValueError(
            f"Variável '{var_name}' deve ser um número inteiro: '{raw_value}'."
        ) from exc

    if not (1 <= port <= 65535):
        raise ValueError(
            f"Variável '{var_name}' fora da faixa válida (1-65535): {port}."
        )
    return port


def _resolve_path(raw_path: str) -> Path:
    """Resolve caminhos relativos tomando a raiz do projeto como base.
    Resolves relative paths against the project root directory.
    """
    path = Path(raw_path.strip())
    return path if path.is_absolute() else (BASE_DIR / path).resolve()


@dataclass(frozen=True)
class Settings:
    """Contrato imutável das configurações do BateNota.
    Immutable contract for BateNota settings.

    Usar `frozen=True` impede alterações acidentais em tempo de execução,
    evitando efeitos colaterais difíceis de depurar.
    Using `frozen=True` prevents accidental runtime mutations,
    avoiding hard-to-debug side effects.
    """

    app_env: str
    log_level: str
    data_sample_dir: Path
    data_input_dir: Path
    data_output_dir: Path
    sqlite_db_path: Path
    value_tolerance: Decimal
    api_host: str
    api_port: int

    def ensure_directories(self) -> None:
        """Garante que os diretórios locais de entrada, saída e banco existam.
        Ensures local input, output, and database directories exist.
        """
        for directory in (
            self.data_sample_dir,
            self.data_input_dir,
            self.data_output_dir,
            self.sqlite_db_path.parent,
        ):
            directory.mkdir(parents=True, exist_ok=True)


def load_settings(env_file: Path | None = None) -> Settings:
    """Carrega e valida as configurações do `.env` e de variáveis de ambiente.
    Loads and validates settings from `.env` and environment variables.
    """
    target_env = env_file if env_file is not None else (BASE_DIR / ".env")
    # override=False respeita variáveis já definidas pelo SO ou por testes (pytest)
    # override=False respects variables already set by the OS or tests (pytest)
    load_dotenv(dotenv_path=target_env, override=False)

    log_level = os.getenv("LOG_LEVEL", "INFO").strip().upper()
    if log_level not in VALID_LOG_LEVELS:
        raise ValueError(
            f"LOG_LEVEL inválido: '{log_level}'. Use um de: {sorted(VALID_LOG_LEVELS)}."
        )

    cfg = Settings(
        app_env=os.getenv("APP_ENV", "development").strip(),
        log_level=log_level,
        data_sample_dir=_resolve_path(os.getenv("DATA_SAMPLE_DIR", "data/sample")),
        data_input_dir=_resolve_path(os.getenv("DATA_INPUT_DIR", "data/input")),
        data_output_dir=_resolve_path(os.getenv("DATA_OUTPUT_DIR", "data/output")),
        sqlite_db_path=_resolve_path(os.getenv("SQLITE_DB_PATH", "data/historico.db")),
        value_tolerance=_parse_decimal(
            os.getenv("TOLERANCIA_VALOR", "0.00"), "TOLERANCIA_VALOR"
        ),
        api_host=os.getenv("API_HOST", "127.0.0.1").strip(),
        api_port=_parse_port(os.getenv("API_PORT", "8000"), "API_PORT"),
    )
    cfg.ensure_directories()
    return cfg


def setup_logging(level_name: str = "INFO") -> logging.Logger:
    """Configura logging padronizado sem duplicar handlers em múltiplas chamadas.
    Configures standardized logging without duplicating handlers across calls.
    """
    level = getattr(logging, level_name.upper(), logging.INFO)
    root_logger = logging.getLogger()
    root_logger.setLevel(level)

    if not root_logger.handlers:
        handler = logging.StreamHandler()
        formatter = logging.Formatter(
            fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        handler.setFormatter(formatter)
        root_logger.addHandler(handler)

    return logging.getLogger("batenota")


# Instância padrão pronta para importação pelos demais módulos
# Default instance ready to be imported by other modules
settings = load_settings()


if __name__ == "__main__":
    # Autoteste rápido de inicialização (sem imprimir segredos)
    # Quick startup self-check (without printing secrets)
    logger = setup_logging(settings.log_level)
    logger.info("BateNota: configuração carregada com sucesso.")
    logger.info("Ambiente: %s | Log: %s", settings.app_env, settings.log_level)
    logger.info("Diretório sample: %s", settings.data_sample_dir)
    logger.info("Diretório input:  %s", settings.data_input_dir)
    logger.info("Diretório output: %s", settings.data_output_dir)
    logger.info("Banco SQLite:     %s", settings.sqlite_db_path)
    logger.info("Tolerância (R$):  %s", settings.value_tolerance)
    logger.info("API local:        http://%s:%d", settings.api_host, settings.api_port)
