from fastapi import APIRouter

from app.api.v1.endpoints import (
    admin,
    auth,
    chat,
    dashboard,
    files,
    health,
    meetings,
    ws,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(files.router)
api_router.include_router(meetings.router)
api_router.include_router(chat.router)
api_router.include_router(dashboard.router)
api_router.include_router(admin.router)
api_router.include_router(health.router)
api_router.include_router(ws.router)
