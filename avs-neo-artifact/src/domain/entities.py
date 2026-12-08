"""Domain-Entities generiert aus datenmodell "Datenmodell: AVS Neo Entities (Identity, Request, Realisation)".

Konzept v009 12.1.1 (Domain Layer): 1:1-Ueberfuehrung des Ebene-2-
Artefakts in reine Pydantic-Modelle (Dependency Rule, AD-v009-05).
KEIN I/O: keine Datenbank-, HTTP- oder Datei-Importe.
"""
from __future__ import annotations

from pydantic import BaseModel, Field

class Identity(BaseModel):
    """Entitaet "identity" (datenmodell datenmodell-7715e2)."""
    id: str = ""
    name: str = ""
    email: str = ""
    role: str = ""
    department: str = ""
    status: str = ""

class Request(BaseModel):
    """Entitaet "request" (datenmodell datenmodell-7715e2)."""
    id: str = ""
    title: str = ""
    status: str = ""
    priority: str = ""
    created_by: str = ""

class Realisation(BaseModel):
    """Entitaet "realisation" (datenmodell datenmodell-7715e2)."""
    id: str = ""
    version: str = ""
    status: str = ""
    effort: int = 0

# --- IDM entities (RBAC, JML, PII) ---

class User(BaseModel):
    """User entity with PII-protected email fields."""
    id: str = ""
    name: str = ""
    email_encrypted: str = ""
    email_bidx: str = ""
    role: str = ""
    status: str = ""

class Role(BaseModel):
    """Role entity with permission list."""
    id: str = ""
    name: str = ""
    permissions: list[str] = Field(default_factory=list)

class Permission(BaseModel):
    """Permission entity: resource + action."""
    id: str = ""
    resource: str = ""
    action: str = ""

class Auditlog(BaseModel):
    """Audit log entry with encrypted details."""
    id: str = ""
    user_id: str = ""
    action: str = ""
    details_encrypted: str = ""
