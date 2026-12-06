from fastapi import APIRouter

from api.v0.clients.documents.views import router as documents_router
from api.v0.clients.views import router as clients_router
from api.v0.search.views import router as search_router

v0_router = APIRouter(prefix="/v0")

v0_router.include_router(clients_router)
v0_router.include_router(documents_router)
v0_router.include_router(search_router)

__all__ = ["v0_router"]
