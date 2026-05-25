from functools import lru_cache
import logging
import sys
from pathlib import Path

from dotenv import load_dotenv
from pydantic_settings import BaseSettings

# ---------------------------------------------------------------------------
# Environment
# ---------------------------------------------------------------------------

# Load variables from the .env file in the project root into os.environ.
load_dotenv(str(Path(__file__).parent / ".env"))

# Path constants for data files (relative to project root).
_DATA_DIR = Path(__file__).parent / "data"
_SCHEMA_PATH = _DATA_DIR / "schema.sql"
_EXAMPLES_PATH = _DATA_DIR / "examples.sql"

# ---------------------------------------------------------------------------
# Pydantic settings (OpenRouter API config)
# ---------------------------------------------------------------------------

class Settings(BaseSettings):
    """Application settings loaded from environment variables (.env)."""
    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_model: str = "openrouter/owl-alpha"
    openrouter_temperature: float = 0
    openrouter_max_tokens: int = 512


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()


# ---------------------------------------------------------------------------
# Schema loading
# ---------------------------------------------------------------------------

@lru_cache
def load_schema() -> str:
    """
    Load the schema SQL string from data/schema.sql.

    Returns
    -------
    str
        The schema SQL (CREATE TABLE statements).
    """
    return _SCHEMA_PATH.read_text().strip()


# ---------------------------------------------------------------------------
# Few-shot examples loading
# ---------------------------------------------------------------------------

@lru_cache
def load_examples() -> str:
    """
    Load few-shot examples text from data/examples.sql.

    Returns
    -------
    str
        The raw examples text (comment/SQL pairs).
    """
    return _EXAMPLES_PATH.read_text().strip()


# ---------------------------------------------------------------------------
# Logger
# ---------------------------------------------------------------------------

@lru_cache
def get_logger(name: str = "nltosql") -> logging.Logger:
    """
    Return a cached logger that prints timestamp, file name, function name,
    line number, and message to stdout.

    Parameters
    ----------
    name : str
        Logger name (default: "nltosql").

    Returns
    -------
    logging.Logger
        A configured logger instance.
    """
    logger = logging.getLogger(name)

    # Only add a handler if one isn't already attached (avoid duplicate lines)
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)

        # Format: timestamp | filename | function | line | message
        fmt = logging.Formatter(
            fmt="%(asctime)s | %(filename)s | %(funcName)s | line %(lineno)d | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        handler.setFormatter(fmt)
        logger.addHandler(handler)

    logger.setLevel(logging.DEBUG)
    return logger
