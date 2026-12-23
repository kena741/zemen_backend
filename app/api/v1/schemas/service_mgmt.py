"""Backward-compatible re-export for provider service schemas."""

from app.api.v1.schemas.provider.services import (
    ServiceCreate,
    ServiceDeleteResult,
    ServiceImageItem,
    ServiceLocation,
    ServiceOut,
    ServicePatch,
)

__all__ = [
    "ServiceCreate",
    "ServiceDeleteResult",
    "ServiceImageItem",
    "ServiceLocation",
    "ServiceOut",
    "ServicePatch",
]
