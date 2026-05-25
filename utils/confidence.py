# ---------------------------------------------------------------------------
# Composite confidence scoring
# ---------------------------------------------------------------------------
# The composite score is a weighted sum of four signals:
#   1. LLM self-reported confidence  (weight 0.40)
#   2. Schema-alignment ratio         (weight 0.25)
#   3. Execution success              (weight 0.20)
#   4. Result plausibility            (weight 0.15)
# ---------------------------------------------------------------------------

_W_LLM_CONFIDENCE = 0.40
_W_SCHEMA_ALIGN = 0.25
_W_EXECUTION = 0.20
_W_RESULT = 0.15

# Thresholds for result-plausibility scoring
_MAX_PLAUSIBLE_ROWS = 10_000


def score_result_plausibility(row_count: int, executed_ok: bool) -> float:
    """
    Score whether the result set looks plausible.

    - If execution failed → 0.0
    - If execution succeeded but returned 0 rows → 0.5 (could be legitimate)
    - If execution succeeded with a reasonable row count → 1.0
    - If execution succeeded but row count is very high → penalize toward 0.7
    """
    if not executed_ok:
        return 0.0
    if row_count == 0:
        return 0.5
    if row_count > _MAX_PLAUSIBLE_ROWS:
        return 0.7
    return 1.0


def compute_confidence(
    llm_confidence: float,
    schema_alignment: float,
    executed_ok: bool,
    row_count: int,
) -> float:
    """
    Compute a composite confidence score in [0.0, 1.0].

    Parameters
    ----------
    llm_confidence : float
        Self-reported confidence from the LLM (0.0–1.0).
    schema_alignment : float
        Fraction of referenced tables/columns found in the schema (0.0–1.0).
    executed_ok : bool
        Whether the query executed without error.
    row_count : int
        Number of rows returned by the query.

    Returns
    -------
    float
        Composite confidence score, rounded to 2 decimal places.
    """
    result_score = score_result_plausibility(row_count, executed_ok)
    execution_score = 1.0 if executed_ok else 0.0

    composite = (
        _W_LLM_CONFIDENCE * llm_confidence
        + _W_SCHEMA_ALIGN * schema_alignment
        + _W_EXECUTION * execution_score
        + _W_RESULT * result_score
    )
    return round(max(0.0, min(1.0, composite)), 2)
