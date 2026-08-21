"""Payment gateway abstractions and provider adapters."""

from .registry import get_gateway

__all__ = ["get_gateway"]
