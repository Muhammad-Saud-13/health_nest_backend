from fastapi import APIRouter

from app.api.v1.endpoints import (
    auth,
    classifications,
    health,
    sensor_data,
    shift_sessions,
    shift_types,
)

api_v1_router = APIRouter()
api_v1_router.include_router(auth.router)
api_v1_router.include_router(health.router)
api_v1_router.include_router(shift_sessions.router)
api_v1_router.include_router(shift_types.router)
api_v1_router.include_router(sensor_data.router)
api_v1_router.include_router(classifications.router)
