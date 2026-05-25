import sqlite3
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from nltosql.generator import generate_sql
from utils.database import execute_query, get_db_connection
from utils.confidence import compute_confidence
from datatonl import interpret_result
from config import get_logger

logger = get_logger()

# ---------------------------------------------------------------------------
# Pydantic request / response models
# ---------------------------------------------------------------------------

class AskRequest(BaseModel):
    """Request body for the /ask endpoint."""
    question: str
    

class GenerateResponse(BaseModel):
    """Response body for the /generate-sql endpoint."""
    question: str
    generated_sql: str


class AskResponse(BaseModel):
    """Response body for the /ask endpoint — mirrors the spec in requirements.md."""
    question: str
    generated_sql: str
    answer: str
    row_count: int
    confidence: float


# ---------------------------------------------------------------------------
# Router
# ---------------------------------------------------------------------------

router = APIRouter(prefix="/sql", tags=["sql"])


@router.post("/generate-sql", response_model=GenerateResponse)
def generate_sql_endpoint(request: AskRequest):
    """
    Convert a natural language question into a validated SQL SELECT query.

    Returns the generated SQL without executing it.
    """
    try:
        sql, _confidence, _alignment = generate_sql(request.question)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc))

    return {
        "question": request.question,
        "generated_sql": sql,
    }


@router.post("/ask", response_model=AskResponse)
def ask_endpoint(request: AskRequest):
    """
    Full pipeline: NL → SQL → execute → interpret.

    Returns the generated SQL, a natural-language answer, row count,
    and a composite confidence score.
    """
    # Step 1: Generate SQL (returns query + LLM confidence + alignment)
    # If the LLM flags the question as AMBIGUOUS, generate_sql raises ValueError
    # with a specific message — we catch it and return early.
    ambiguous = False
    llm_confidence = 0.0
    schema_alignment = 0.0
    sql = ""
    try:
        sql, llm_confidence, schema_alignment = generate_sql(request.question)
    except ValueError as exc:
        error_msg = str(exc)
        if "ambiguous" in error_msg.lower():
            ambiguous = True
            logger.info(f"Question flagged as ambiguous: {error_msg}")
        else:
            raise HTTPException(status_code=400, detail=error_msg)
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc))

    # If ambiguous, skip execution and return early with low confidence
    if ambiguous:
        return {
            "question": request.question,
            "generated_sql": "",
            "answer": (
                "Your question is ambiguous or cannot be answered with the "
                "available database schema. Please rephrase or provide more details."
            ),
            "row_count": 0,
            "confidence": 0.0,
        }

    # Step 2: Execute against SQLite
    executed_ok = False
    rows = []
    try:
        conn = get_db_connection()
        rows = execute_query(conn, sql)
        executed_ok = True
    except sqlite3.Error as exc:
        raise HTTPException(
            status_code=500, detail=f"SQL execution error: {exc}"
        )
    finally:
        conn.close()

    # Step 3: Interpret results via LLM
    answer = interpret_result(request.question, sql, rows)

    # Step 4: Compute composite confidence
    confidence = compute_confidence(
        llm_confidence=llm_confidence,
        schema_alignment=schema_alignment,
        executed_ok=executed_ok,
        row_count=len(rows),
    )

    return {
        "question": request.question,
        "generated_sql": sql,
        "answer": answer,
        "row_count": len(rows),
        "confidence": confidence,
    }
