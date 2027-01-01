"""Aggregates all API routers so main.py stays thin."""
from fastapi import APIRouter

from app.api.routes import documents, health, uploads

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(uploads.router)
api_router.include_router(documents.router)
