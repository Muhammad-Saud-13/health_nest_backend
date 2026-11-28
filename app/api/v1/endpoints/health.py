from fastapi import APIRouter

from app.schemas.common import StatusResponse

router = APIRouter()

@router.get("/health", response_model=StatusResponse, tags=["health"])
async def health() -> StatusResponse:
    return StatusResponse(status="ok")
