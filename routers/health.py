from fastapi import APIRouter
from pydantic import BaseModel

# ---------------------------------------------------------------------------
# Pydantic response model
# ---------------------------------------------------------------------------

class HealthResponse(BaseModel):
    """Response body for the /health endpoint."""
    status: str


# ---------------------------------------------------------------------------
# Router
# ---------------------------------------------------------------------------

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health_check():
    """Health-check endpoint. Returns 200 when the service is running."""
    return {"status": "ok"}
