import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routers.accessibility_router import router as accessibility_router
from app.routers.form_router import router as form_router
from app.routers.screen_router import router as screen_router
from app.routers.ui_test_router import router as ui_test_router
from app.routers.wireframe_router import router as wireframe_router


app = FastAPI(title="Frontend Copilot")


allowed_origins = [
    origin.strip().rstrip("/")
    for origin in os.getenv(
        "CORS_ALLOWED_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    ).split(",")
    if origin.strip()
]


app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type"],
    max_age=600,
)


app.include_router(wireframe_router)
app.include_router(screen_router)
app.include_router(form_router)
app.include_router(accessibility_router)
app.include_router(ui_test_router)


@app.get("/")
def health() -> dict[str, str]:
    return {
        "status": "healthy",
        "service": "frontend-copilot",
    }