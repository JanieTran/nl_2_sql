# NL-to-SQL: Natural Language → SQL → Answer System

A FastAPI service that converts natural language questions into SQL queries, executes them against a SQLite database, and returns human-readable answers. Built with prompt engineering, multi-layer validation, and defense-in-depth safety.

## Architecture

```
User Question
     │
     ▼
┌─────────────────────────────────────────────────────────┐
│  FastAPI Router  (routers/sql.py)                       │
│  POST /sql/generate-sql  — NL → SQL only                │
│  POST /sql/ask           — NL → SQL → Execute → Answer  │
└────────────────────────┬────────────────────────────────┘
                         │
          ┌──────────────┼──────────────┐
          ▼              ▼              ▼
   ┌────────────┐  ┌───────────┐  ┌────────────┐
   │ Confidence │  │  Prompt   │  │  Input     │
   │ Scorer     │  │  Builder  │  │  Sanitizer │
   │ (metadata) │  │           │  │  (prompt)  │
   └──────┬─────┘  └─────┬─────┘  └────────────┘
          │              │
          │              ▼
          │       ┌───────────┐
          │       │ Generator │  ← LLM call #1 (NL → SQL)
          │       └─────┬─────┘
          │             │
          │             ▼
          │       ┌───────────┐
          │       │ Validator │  ← 4-layer safety check
          │       └─────┬─────┘
          │             │ (pass)
          │             ▼
          │       ┌──────────────────────┐
          │       │  SQLite (in-memory)  │
          │       │  utils/database.py   │
          │       └──────────┬───────────┘
          │                  │ (rows)
          │                  ▼
          │       ┌──────────────────────┐
          │       │  Interpreter         │  ← LLM call #2 (rows → NL)
          │       │  datatonl/interpret  │
          │       └──────────┬───────────┘
          │                  │
          └──────────────────┤
                             ▼
                    ┌────────────────┐
                    │  Response      │
                    │  {sql, answer, │
                    │   confidence,  │
                    │   row_count}   │
                    └────────────────┘
```

## Project Structure

```
.
├── config.py                 # Settings, schema/examples loading, logging
├── main.py                   # FastAPI app entry point
├── requirements.txt          # Python dependencies
├── .env                      # OpenRouter API key + model config
├── data/
│   ├── schema.sql            # CREATE TABLE statements
│   ├── sample_data.sql       # 10 customers, 30 orders
│   └── examples.sql          # 5 few-shot examples
├── nltosql/
│   ├── prompt.py             # System prompt + schema injection + JSON response schema
│   ├── generator.py          # NL → SQL via LLM + validation
│   └── validator.py          # 4-layer SQL validation pipeline
├── datatonl/
│   └── interpret.py          # SQL results → natural language answer
├── utils/
│   ├── llm.py                # OpenRouter API client (15s timeout)
│   ├── database.py           # In-memory SQLite connection + query execution
│   └── confidence.py         # Composite confidence scoring
└── routers/
    ├── health.py             # GET /health
    └── sql.py                # POST /sql/generate-sql, POST /sql/ask
```

## API Endpoints

### `POST /sql/generate-sql`

Converts a question to validated SQL without executing it.

**Request:**
```json
{ "question": "How many customers are from Thailand?" }
```

**Response:**
```json
{
  "question": "How many customers are from Thailand?",
  "generated_sql": "SELECT COUNT(*) FROM customers WHERE country = 'Thailand';"
}
```

### `POST /sql/ask`

Full pipeline: NL → SQL → execute → interpret → answer.

**Request:**
```json
{ "question": "What is the total order amount for each customer?" }
```

**Response:**
```json
{
  "question": "What is the total order amount for each customer?",
  "generated_sql": "SELECT c.name, SUM(o.amount) AS total_amount FROM customers c JOIN orders o ON c.id = o.customer_id GROUP BY c.id, c.name;",
  "answer": "Alice Johnson spent $169.97, Bob Smith spent $99.98, ...",
  "row_count": 10,
  "confidence": 0.95
}
```

### `GET /health`

Health check. Returns `{"status": "ok"}`.

## Safety & Guardrails

The system uses **defense-in-depth** with multiple independent layers:

### Layer 1 — Prompt-Level Input Validation
The system prompt instructs the LLM to detect and reject prompt injection attempts (e.g., "ignore previous instructions", "system:", "###"), embedded malicious SQL, and non-genuine questions. These are returned as `AMBIGUOUS` with low confidence.

### Layer 2 — Output Validation (`nltosql/validator.py`)
Every generated query passes through four checks:
1. **SELECT-only** — rejects any non-SELECT statement
2. **Dangerous keyword detection** — blocks `DROP`, `DELETE`, `INSERT`, `UPDATE`, `ALTER`, `CREATE`, `EXEC`, `PRAGMA` using sqlparse tokenization (not naive string matching)
3. **Schema completeness** — every table and column reference is verified against the parsed schema; aliases from aggregate functions (e.g., `COUNT(*) AS purchase_count`) are excluded from validation
4. **SQLite EXPLAIN** — syntax validation against an in-memory SQLite instance loaded with the real schema

### Layer 3 — Structured LLM Output
Uses OpenRouter's `json_schema` response format with the `response-healing` plugin, ensuring the LLM returns parseable `{sql_query, confidence_score}` JSON rather than free-form text.

### Layer 4 — Execution Isolation
Queries run against a fresh in-memory SQLite database per request — no persistent state, no file system access, no network access from the database layer.

## Prompt Design

The system prompt (`nltosql/prompt.py`) includes:

- **Full schema DDL** — the LLM sees the exact `CREATE TABLE` statements
- **Valid columns listing** — per-table column summary to reduce hallucination
- **Input validation rules** — detect injection, role-play, and non-genuine queries
- **5 few-shot examples** — covering COUNT, SUM+JOIN, date filters, GROUP BY+HAVING
- **Confidence scoring guide** — 5-level rubric for self-reported confidence
- **Strict output rules** — SQL only, no markdown, no comments, must end with `;`

## Confidence Scoring

A composite score from four weighted signals (`utils/confidence.py`):

| Signal | Weight | Source |
|---|---|---|
| LLM self-reported confidence | 0.40 | LLM's own assessment |
| Schema-alignment ratio | 0.25 | Validator: fraction of valid table/column refs |
| Execution success | 0.20 | Whether SQLite executed without error |
| Result plausibility | 0.15 | Row count sanity check (0 rows → 0.5, >10k → 0.7) |

## Reducing Hallucinated Columns

Hallucination is mitigated at three levels:

1. **Prompt** — explicit "Valid columns" listing + "Do NOT invent column names"
2. **Validation** — every column reference checked against parsed schema DDL
3. **Aliases** — SELECT-clause aliases (e.g., `AS purchase_count`) are tracked and excluded from schema validation, preventing false positives

## Configuration

Environment variables (`.env`):

| Variable | Default | Purpose |
|---|---|---|
| `OPENROUTER_API_KEY` | *(required)* | API key for OpenRouter |
| `OPENROUTER_BASE_URL` | `https://openrouter.ai/api/v1` | API base URL |
| `OPENROUTER_MODEL` | `openrouter/owl-alpha` | Model to use |
| `OPENROUTER_TEMPERATURE` | `0` | Sampling temperature |
| `OPENROUTER_MAX_TOKENS` | `512` | Max tokens per response |

## Dynamic Schema & Few-shot Examples Injection

The system reads its database schema and few-shot examples from the `data/` directory at startup. To customise them:

### Schema (`data/schema.sql`)

Edit the `CREATE TABLE` statements to match your database. The prompt builder (`nltosql/prompt.py`) automatically parses the DDL and injects both the raw schema and a per-table column listing into the system prompt. The validator (`nltosql/validator.py`) also re-parses this file at runtime to check every table and column reference in generated queries — so schema changes are reflected in both prompt and validation without any code changes.

### Few-shot examples (`data/examples.sql`)

Add or edit the comment/SQL pairs to steer the LLM's output format. Each example should follow the pattern:

```sql
-- <natural language question>
<SQL query>;
```

These examples are injected directly into the system prompt. They should cover the types of queries you expect (aggregations, joins, filters, etc.) and demonstrate the output style you want (table aliases, date formats, column naming).

### Sample data (`data/sample_data.sql`)

This file populates the in-memory SQLite database used for query execution. It is **only needed for the in-memory prototype**, if you switch to a real persistent database, you can remove this file entirely and point `get_db_connection()` at your actual database instance.

## Running the Service

```bash
pip install -r requirements.txt
# Set your OpenRouter API key in .env
uvicorn main:app --reload
```

## Design Decisions & Discussion

### Why `temperature=0`?

Deterministic outputs are critical for a SQL generation system. With `temperature=0`, the LLM always produces the same query for the same input, making the system predictable, debuggable, and testable.

### How would you evaluate this system?

- **Accuracy**: Curate a labeled test set of (question, expected SQL) pairs and measure exact-match and execution-match rates.
- **Safety**: Red-team with prompt injection attempts, SQL injection payloads, and ambiguous questions. Track the AMBIGUOUS rate and false-negative rate (dangerous queries that slip through).
- **Confidence calibration**: Check whether the composite confidence score correlates with actual correctness (e.g., questions rated 0.8+ should be correct ≥80% of the time).
- **Latency**: Measure end-to-end p50/p95/p99 latency. The two LLM calls (generate + interpret) dominate.

### Why OpenRouter?

OpenRouter is used as the LLM provider for several practical reasons:

- **Free model access** — OpenRouter offers free-tier access to capable models without requiring a paid subscription to OpenAI, Anthropic, or other providers. This keeps the system free to run for the scope of this test.
- **Structured JSON output** — OpenRouter supports the `json_schema` response format, which forces the LLM to return a well-structured `{sql_query, confidence_score}` object instead of free-form text. This eliminates fragile parsing logic and makes the generator reliably extract the SQL and confidence from every response.
- **Response healing plugin** — OpenRouter's `response-healing` plugin automatically repairs malformed JSON from the LLM (truncated output, missing braces, etc.), adding resilience without any extra code.
- **No extra dependencies** — OpenRouter exposes a standard OpenAI-compatible chat completions endpoint, so the system uses the plain `requests` library directly.

## Gaps & What's Needed for Production

This project is a working prototype that demonstrates the core NL-to-SQL pipeline. Several areas still need hardening before it's production-ready.

### Feedback Loop for Execution Failures

Currently the pipeline is a single linear pass: generate → validate → execute. The validator catches syntax errors and schema mismatches, but it can't predict every runtime failure. For example, a query might reference a valid column but use it in a context that causes a runtime error (type mismatches, ambiguous column references in joins, etc.).

**Potential solution:** Add a feedback loop. When `execute_query` raises a `sqlite3.Error`, capture the error message and feed it to a second LLM call — a "SQL debugging agent" — along with the original question, the failed SQL, and the error. The debugging agent produces a corrected query, which goes back through the validation layer. This retry loop would run for a bounded number of rounds (e.g., max 2) before giving up and returning the error to the user.

### Multi-Query Decomposition

Currently the generation agent returns exactly one SQL query per question. This works for straightforward questions, but real-world users often ask compound questions that are best answered by multiple queries — for example:

- *"Who are the top 3 customers by orders, and what did they buy?"* → needs a ranking query + a detail query
- *"Show me monthly trends for the last 6 months alongside the overall average"* → needs a time-series query + an aggregate query

Without multi-query support, the LLM must cram everything into a single query (often incorrectly), or silently ignore parts of the question.

**Potential solution:** Evolve the generator to decompose the question into multiple queries, execute them independently, and the interpreter would synthesise results from all sub-queries into a single coherent answer. A max limit (e.g., 3) prevents unbounded decomposition. The single-query path remains as the default for simple questions.

### Conversation / Session Memory

Every request is stateless — the system has no memory of past questions or results. This means follow-up questions like "What about the previous result?" or "Now filter by Thailand" can't be resolved in context. A production system should maintain conversation history (e.g., via a session store) and feed the last N turns into the prompt so the LLM can resolve references to prior queries and build on previous results.

### Feedback Mechanism

There's no way for users to flag incorrect answers or for the system to learn from mistakes. A production system should include a feedback loop: let users thumbs-down bad answers, log the (question, generated SQL, error/failure) tuple, and use that data to improve few-shot examples, refine the prompt, and build a regression test suite over time.

### Proper Database Connection

The current implementation spawns a fresh in-memory SQLite database per request, loaded with schema + sample data for the sake of an MVP, but a production system needs a proper persistent database (PostgreSQL, MySQL, etc.) with connection pooling, migrations, and real data. The `get_db_connection()` / `execute_query()` abstraction in `utils/database.py` is already decoupled from the router, so swapping in a real DB backend would be straightforward. 

Additionally, the database account used for connecting should be restricted to a **read-only role** — even though the application only generates SELECT queries, this provides a critical last line of defense at the database level against any malicious write operations that might slip through all other guardrails.

## How AI Was Used to Build This Repo

This project was developed with AI-assisted coding:

- **Code generation** — The initial scaffolding of all modules was produced through iterative AI conversations. Each file was generated, reviewed, refined, and tested in feedback loops: describe the intent, get code, spot issues, correct, repeat.

- **Architecture decisions** — The multi-layer safety design (prompt-level input validation → output validation → structured LLM output → execution isolation) emerged from AI-assisted brainstorming. Tradeoffs like "separate sanitizer module vs. prompt-level injection detection" were debated and resolved through discussion.

- **Debugging** — The general debugging flow across the project: observe the failure (unexpected output, error message, or crash), isolate the responsible module, trace the data flow to understand why the behavior diverged from expectations, hypothesize a fix, apply it, and re-test — repeating until the issue is resolved. AI assistance was used throughout to interpret error messages, reason about edge cases, and validate that fixes didn't introduce regressions elsewhere.

- **Documentation** — This README was drafted and refined entirely through AI collaboration — from the initial structure to the detailed gap analysis and design discussion sections.

- **How I involve in the loop** — Defined the requirements, made all architectural decisions, reviewed every AI-generated change, caught edge cases the AI missed, and drove the iterative refinement of both code and documentation. The AI accelerated implementation; the human provided judgment, direction, and quality control.
