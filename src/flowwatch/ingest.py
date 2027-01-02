"""Compatibilidade da carga demonstrativa e da consulta de fontes ativas."""

from .storage import KINDS, sources
from .storage.demo import DEMO_CALL_BASE, MANIFEST, load

__all__ = ["DEMO_CALL_BASE", "KINDS", "MANIFEST", "load", "sources"]
