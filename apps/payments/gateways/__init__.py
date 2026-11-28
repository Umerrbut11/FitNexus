"""Payment gateway abstractions and provider adapters (manual, JazzCash, Easypaisa)."""

from .registry import get_gateway, get_online_gateway

__all__ = ["get_gateway", "get_online_gateway"]
