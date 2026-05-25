from typing import Any, Dict, List

from config import get_settings, get_logger
from utils.llm import call_llm

logger = get_logger()


def _format_rows_table(rows: List[Dict[str, Any]]) -> str:
    """
    Format a list of row dicts into a readable plain-text table.

    Parameters
    ----------
    rows : list[dict]
        Each dict maps column name → value.

    Returns
    -------
    str
        A multi-line string with header and one line per row.
    """
    if not rows:
        return "(no data)"

    columns = list(rows[0].keys())

    # Header line
    header = " | ".join(columns)
    separator = "-+-".join("-" * len(c) for c in columns)

    # Data lines
    lines = []
    for row in rows:
        lines.append(" | ".join(str(row.get(c, "")) for c in columns))

    return "\n".join([header, separator] + lines)


def interpret_result(
    question: str,
    sql: str,
    rows: List[Dict[str, Any]],
) -> str:
    """
    Produce a natural-language answer to the question using the query results.

    Sends the question and a formatted table of results to the LLM and
    returns its response.  If *rows* is empty a short message is returned
    immediately without calling the LLM.

    Parameters
    ----------
    question : str
        The original natural language question.
    sql : str
        The SQL that was executed (kept for interface compatibility;
        not sent to the LLM).
    rows : list[dict]
        Result rows returned by the database.

    Returns
    -------
    str
        A concise, human-readable answer.
    """
    # Handle empty results without an LLM call
    if not rows:
        logger.info("No rows returned; skipping LLM call.")
        return "No results found for your question."

    logger.info("Calling LLM to interpret %d row(s).", len(rows))

    # Build a readable table of the results for the prompt
    table = _format_rows_table(rows)

    # Build the messages array
    system_content = """
    You are a data analyst assistant. Your job is to answer a user's 
    question in plain English, based on results retrieved from a database.

    Rules:
    1. Answer the question directly in 1-3 sentences. Do not pad with filler.
    2. Never mention SQL, queries, tables, column names, or database internals.
    5. If there are many rows, summarise the pattern rather than listing all values.
    6. Do not invent information not present in the results.
    7. Format currency values with the appropriate symbol and two decimal places.
    8. Use natural, conversational English — avoid jargon or technical language.
    """
    user_content = f"""
    Question: {question}
    Query results:
    {table}
    """
    messages = [
        {"role": "system", "content": system_content},
        {"role": "user", "content": user_content},
    ]

    # Build config from settings
    s = get_settings()
    config = {
        "api_key": s.openrouter_api_key,
        "base_url": s.openrouter_base_url,
        "model": s.openrouter_model,
        "temperature": s.openrouter_temperature,
        "max_tokens": s.openrouter_max_tokens,
    }

    logger.info("Calling LLM interpretation...")
    answer = call_llm(messages, config).strip()
    logger.info("LLM interpretation received.")
    return answer
