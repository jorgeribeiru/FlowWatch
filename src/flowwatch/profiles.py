"""Caminho de compatibilidade dos perfis de banco."""

from .storage.profiles import DATABASES, ensure_profile, profile

__all__ = ["DATABASES", "ensure_profile", "profile"]
