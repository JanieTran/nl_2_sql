import re
import sqlite3
import sqlparse
from typing import Dict, List, Set, Tuple
from config import get_logger, load_schema
from .prompt import parse_columns
from sqlparse.sql import Function, Identifier, IdentifierList, Parenthesis
from sqlparse.tokens import Keyword

logger = get_logger()

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

DANGEROUS_KEYWORDS = frozenset({
    "DROP", "DELETE", "UPDATE", "INSERT", "ALTER", "CREATE", "EXEC", "PRAGMA",
})


# ---------------------------------------------------------------------------
# 1. clean_sql — strip markdown and whitespace
# ---------------------------------------------------------------------------

def clean_sql(raw: str) -> str:
    """
    Clean raw LLM output into a plain SQL string.

    - Strips leading/trailing whitespace.
    - Removes accidental markdown code fences (```sql ... ```).
    """
    cleaned = raw.strip()

    # Remove markdown code fences: ```sql ... ``` or ``` ... ```
    cleaned = re.sub(r"^```(?:sql)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)

    return cleaned.strip()


# ---------------------------------------------------------------------------
# 2. check_dangerous_keywords — block DDL/DML and PRAGMA
# ---------------------------------------------------------------------------

def check_dangerous_keywords(sql: str) -> None:
    """
    Reject SQL containing dangerous keywords (DROP, DELETE, PRAGMA, etc.).

    Uses sqlparse tokenization to only check real SQL keyword tokens,
    avoiding false positives from words embedded in identifiers or string
    literals.
    """
    parsed = sqlparse.parse(sql)[0]

    for token in parsed.flatten():
        if token.ttype is not None and token.ttype in (
            Keyword,
            Keyword.DDL,
            Keyword.DML,
        ):
            if token.value.upper() in DANGEROUS_KEYWORDS:
                raise ValueError(
                    f"Dangerous keyword detected: {token.value.upper()}"
                )

    logger.info("Dangerous keyword check passed.")


# ---------------------------------------------------------------------------
# 3. check_syntax_via_explain — SQLite EXPLAIN validation
# ---------------------------------------------------------------------------

def check_syntax_via_explain(sql: str) -> None:
    """
    Validate SQL syntax by running EXPLAIN against an in-memory SQLite
    database loaded with the schema.
    """
    conn = sqlite3.connect(":memory:")
    try:
        schema_sql = load_schema()
        conn.executescript(schema_sql)
        conn.execute(f"EXPLAIN {sql}")
    except sqlite3.OperationalError as exc:
        raise ValueError(f"SQL syntax error: {exc}") from exc
    finally:
        conn.close()

    logger.info("SQLite EXPLAIN syntax check passed.")


# ---------------------------------------------------------------------------
# 4. check_schema_completeness — validate table/column references
# ---------------------------------------------------------------------------

def _contains_function(token) -> bool:
    """
    Check whether a token tree contains a Function node.

    Used to detect identifiers like ``SUM(o.amount) AS total`` where
    sqlparse wraps the function + alias in an outer Identifier whose
    ``get_real_name()`` returns the function name — not a real column.
    """
    if isinstance(token, Function):
        return True
    if hasattr(token, "tokens"):
        for child in token.tokens:
            if _contains_function(child):
                return True
    return False


def _walk_identifiers(token, tables: Set[str], columns: Set[str], after_from_join: bool = False, aliases: Set[str] = None) -> bool:
    """
    Recursively walk a sqlparse token tree, collecting table and column
    names into the mutable sets provided.

    Handles two tricky cases:
      1. Bare Function tokens (e.g. ``COUNT(DISTINCT c.id)`` in SELECT) —
         the function-name Identifier is skipped, but the parenthesised
         argument list is recursed into.
      2. Identifier tokens that wrap a Function (e.g. ``SUM(o.amount) AS
         total``) — the outer Identifier's get_real_name() is the function
         name and must not be treated as a column.
    """
    # FROM or JOIN keyword → next Identifier is a table
    if token.ttype is Keyword and token.value.upper() in ("FROM", "JOIN"):
        return True

    # Any other major clause keyword → reset the flag
    if token.ttype is Keyword:
        return False

    # Function token: skip the function-name Identifier child, but
    # recurse into Parenthesis children to collect real column refs.
    if isinstance(token, Function):
        for child in token.tokens:
            if isinstance(child, Parenthesis):
                _walk_identifiers(child, tables, columns, after_from_join=False)
        return after_from_join

    # Identifier: classify as table or column based on context.
    # If this Identifier wraps a Function (e.g. "SUM(o.amount) AS total"),
    # skip adding its get_real_name() — it's a function name, not a column.
    if isinstance(token, Identifier):
        if _contains_function(token):
            # This Identifier wraps a function call (e.g. COUNT(DISTINCT
            # c.id) AS customer_count).  Recurse into Function children
            # so we collect real column refs from the function's argument
            # list, but skip plain Identifier children (the alias) and
            # everything else to avoid treating the alias as a column.
            # Collect the alias (if any) so it can be excluded
            # from schema validation (e.g. ORDER BY purchase_count).
            if aliases is not None:
                alias = token.get_alias()
                if alias:
                    aliases.add(alias.lower())
            for child in token.tokens:
                if isinstance(child, (Function, Parenthesis)):
                    _walk_identifiers(child, tables, columns, after_from_join=False, aliases=aliases)
            return False
        if after_from_join:
            tables.add(token.get_real_name().lower())
        else:
            real = token.get_real_name()
            if real is not None:
                columns.add(real.lower())
        return False

    # IdentifierList: walk each child
    if isinstance(token, IdentifierList):
        for ident in token.get_identifiers():
            after_from_join = _walk_identifiers(ident, tables, columns, after_from_join, aliases=aliases)
        return False

    # Recurse into compound tokens (parentheses, Where clause, etc.)
    if hasattr(token, "tokens"):
        for child in token.tokens:
            after_from_join = _walk_identifiers(child, tables, columns, after_from_join, aliases=aliases)

    return after_from_join


def _extract_identifiers(sql: str) -> Tuple[Set[str], Set[str], Set[str]]:
    """
    Extract table and column identifiers from SQL using sqlparse.

    Returns
    -------
    tuple[set[str], set[str], set[str]]
        ``(tables, columns, aliases)`` — each a set of lowercased names.
        ``aliases`` contains column aliases defined in the SELECT clause
        (e.g. ``SELECT COUNT(*) AS purchase_count``) so they can be
        excluded from schema validation.
    """
    parsed = sqlparse.parse(sql)[0]
    tables: Set[str] = set()
    columns: Set[str] = set()
    aliases: Set[str] = set()
    _walk_identifiers(parsed, tables, columns, aliases=aliases)
    return tables, columns, aliases


def check_schema_completeness(sql: str, schema_sql: str = None) -> float:
    """
    Validate that all table and column references in the SQL exist in the
    schema.  Returns an alignment ratio in [0.0, 1.0] representing the
    fraction of referenced entities that are known.

    Parameters
    ----------
    sql : str
        The SQL to validate.
    schema_sql : str, optional
        The schema DDL.  Defaults to loading from data/schema.sql.

    Returns
    -------
    float
        Schema-alignment ratio: 1.0 means every referenced table and
        column is known; lower values indicate hallucinated references.

    Raises
    ------
    ValueError
        If any table or column reference is not in the schema.
    """
    if schema_sql is None:
        schema_sql = load_schema()

    schema_columns: Dict[str, List[str]] = parse_columns(schema_sql)
    known_tables = {t.lower() for t in schema_columns}
    known_columns = set()
    for cols in schema_columns.values():
        known_columns.update(c.lower() for c in cols)

    table_refs, column_refs, aliases = _extract_identifiers(sql)
    logger.info(f"Extracted table references: {table_refs}")
    logger.info(f"Extracted column references: {column_refs}")
    logger.info(f"Extracted aliases: {aliases}")

    # Remove SELECT-clause aliases from column refs — they are not
    # real schema columns and may appear in ORDER BY / HAVING.
    column_refs = column_refs - aliases

    # Count total and matched references for the alignment ratio
    total_refs = len(table_refs) + len(column_refs)
    matched = 0

    for table in table_refs:
        if table in known_tables:
            matched += 1
        else:
            raise ValueError(
                f"Unknown table: '{table}'. Valid tables: {sorted(known_tables)}"
            )

    for col in column_refs:
        if col in known_columns:
            matched += 1
        else:
            raise ValueError(
                f"Unknown column: '{col}'. Valid columns: {sorted(known_columns)}"
            )

    # Alignment ratio (1.0 if everything matched; 0.0 if nothing referenced)
    ratio = matched / total_refs if total_refs > 0 else 1.0
    logger.info("Schema completeness check passed. Alignment ratio: %.2f", ratio)
    return ratio


# ---------------------------------------------------------------------------
# validate_sql — orchestrator that runs all checks
# ---------------------------------------------------------------------------

def validate_sql(sql: str) -> Tuple[str, float]:
    """
    Run all validation checks on the SQL string.

    Returns
    -------
    tuple[str, float]
        The cleaned SQL and a schema-alignment ratio (0.0–1.0).

    Raises
    ------
    ValueError
        On any validation failure.
    """
    cleaned = sql.strip()

    if not cleaned:
        raise ValueError("Generated SQL is empty.")

    logger.info("Starting SQL validation...")

    # --- Remove comments (sqlparse handles /* */ and -- styles) ---
    cleaned = sqlparse.format(cleaned, strip_comments=True).strip()
    logger.info("Comment stripping done.")
    logger.info(f"Query: {cleaned}")

    # --- Must be a single SELECT statement ---
    statements = sqlparse.parse(cleaned)
    if len(statements) > 1:
        raise ValueError("Multiple SQL statements are not allowed.")
    if statements[0].get_type() != "SELECT":
        raise ValueError("Only SELECT queries are allowed.")
    logger.info("Single SELECT check passed.")

    # --- Block dangerous keywords ---
    check_dangerous_keywords(cleaned)

    # --- Validate table/column references against schema ---
    alignment = check_schema_completeness(cleaned)

    # --- SQLite syntax check (spawns in-memory DB) ---
    check_syntax_via_explain(cleaned)

    logger.info("All SQL validation checks passed.")
    return cleaned, alignment
