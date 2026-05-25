import os
import sqlite3
from typing import Any, Dict, List
from config import load_schema

_SAMPLE_DATA_PATH = os.path.join(
    os.path.dirname(__file__), "..", "data", "sample_data.sql"
)


def get_db_connection() -> sqlite3.Connection:
    """
    Create and return a SQLite in-memory database loaded with the schema
    and sample data.

    Returns
    -------
    sqlite3.Connection
        A live connection with the customers + orders tables created
        and populated with mock data.
    """
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row

    # Load schema
    schema_sql = load_schema()
    conn.executescript(schema_sql)

    # Load sample data
    with open(_SAMPLE_DATA_PATH, "r") as fh:
        sample_sql = fh.read()
    conn.executescript(sample_sql)

    return conn


def execute_query(conn: sqlite3.Connection, sql: str) -> List[Dict[str, Any]]:
    """
    Execute a SQL SELECT query and return rows as a list of dicts.

    Parameters
    ----------
    conn : sqlite3.Connection
        Active database connection.
    sql : str
        A validated SELECT statement.

    Returns
    -------
    list[dict]
        Each row is a dict mapping column name -> value.
    """
    cursor = conn.execute(sql)
    columns = [desc[0] for desc in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]
