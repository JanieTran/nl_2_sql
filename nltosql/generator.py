import json
from typing import Tuple
from config import get_settings, load_schema, get_logger
from .prompt import build_prompt, SQL_RESPONSE_SCHEMA
from utils.llm import call_llm
from .validator import clean_sql, validate_sql

logger = get_logger()


def _parse_llm_json(raw: str) -> Tuple[str, float]:
    """
    Parse the LLM's structured JSON response.

    Expects a JSON object with ``sql_query`` and ``confidence_score``
    fields.  Falls back to ``confidence_score=0.5`` if parsing fails.

    Parameters
    ----------
    raw : str
        The raw text returned by the LLM (should be JSON).

    Returns
    -------
    tuple[str, float]
        The SQL query string and the confidence score.
    """
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"LLM did not return valid JSON: {exc}"
        ) from exc

    sql_query = str(data.get("sql_query", "")).strip()
    confidence = float(data.get("confidence_score", 0.5))
    confidence = max(0.0, min(1.0, confidence))  # clamp to [0, 1]

    return sql_query, confidence


def generate_sql(question: str) -> Tuple[str, float, float]:
    """
    Convert a natural language question into a validated SQL query.

    Uses OpenRouter's structured output (JSON schema) with the
    response-healing plugin for reliable parsing.

    Parameters
    ----------
    question : str
        The natural language question.

    Returns
    -------
    tuple[str, float, float]
        A validated SQL SELECT query, the LLM's self-reported
        confidence score (0.0–1.0), and the schema-alignment ratio
        (0.0–1.0) from validation.

    Raises
    ------
    RuntimeError
        If the LLM call fails.
    ValueError
        If the generated SQL fails validation.
    """
    schema = load_schema()

    s = get_settings()
    config = {
        "api_key": s.openrouter_api_key,
        "base_url": s.openrouter_base_url,
        "model": s.openrouter_model,
        "temperature": s.openrouter_temperature,
        "max_tokens": s.openrouter_max_tokens,
    }

    messages = build_prompt(question, schema)
    logger.info("Calling SQL generation...")
    raw = call_llm(
        messages,
        config,
        response_format=SQL_RESPONSE_SCHEMA,
        plugins=[{"id": "response-healing"}],  # OpenRouter plugin to repair malformed JSON
    )

    # Parse the structured JSON response
    sql_query, llm_confidence = _parse_llm_json(raw)
    logger.info(f"LLM self-reported confidence: {llm_confidence}")

    # If the LLM flagged the question as ambiguous, skip validation
    if sql_query.upper() == "AMBIGUOUS":
        logger.info("LLM returned AMBIGUOUS — skipping validation and execution.")
        raise ValueError(
            "The question is ambiguous or cannot be answered with the available schema."
        )

    # Clean and validate the SQL portion only
    cleaned = clean_sql(sql_query)
    validated, alignment = validate_sql(cleaned)
    logger.info(f"Schema-alignment ratio: {alignment}")
    return validated, llm_confidence, alignment
