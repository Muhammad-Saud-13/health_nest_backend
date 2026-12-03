from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import router
from app.core.config import get_settings
from app.core.handlers import install_exception_handlers
from app.core.middleware import RequestBodyLimitMiddleware, RequestContextMiddleware


def create_app() -> FastAPI:
    settings = get_settings()
    application = FastAPI(title=settings.app_name)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:50925"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    application.add_middleware(RequestBodyLimitMiddleware)
    application.add_middleware(RequestContextMiddleware)
    install_exception_handlers(application)
    application.include_router(router, prefix=settings.api_prefix)
    return application


app = create_app()
