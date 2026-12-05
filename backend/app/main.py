from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routers.wireframe_router import router as wireframe_router
from app.routers.screen_router import router as screen_router
from app.routers.form_router import router as form_router
from app.routers.accessibility_router import router as accessibility_router
from app.routers.ui_test_router import router as ui_test_router

app = FastAPI(title="Frontend Copilot")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(wireframe_router)
app.include_router(screen_router)
app.include_router(form_router)
app.include_router(accessibility_router)
app.include_router(ui_test_router)



@app.get("/")
def health():
    return {
        "status": "healthy",
        "service": "frontend-copilot",
    }