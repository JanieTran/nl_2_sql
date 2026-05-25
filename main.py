from fastapi import FastAPI

from routers import health_router, sql_router

app = FastAPI(
    title="NL-to-SQL API",
    description="Convert natural language questions into SQL queries and get answers.",
    version="1.0.0",
)

app.include_router(health_router)
app.include_router(sql_router)
