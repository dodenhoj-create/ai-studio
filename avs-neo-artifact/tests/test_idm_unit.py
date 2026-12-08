"""Unit-Tests IDM-System: RBAC-Regelwerk, Entities, Use-Case, PII-Vault.

Quelle: generierter v009-Artefakt (src/domain, src/compliance).
Laeuft in einem beliebigen Python mit cryptography + pydantic.
"""
from __future__ import annotations

import sys
from pathlib import Path

BASIS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASIS))

from src.domain.entities import Auditlog, Permission, Role, User  # noqa: E402
from src.domain.rules import (  # noqa: E402
    pruefe_entscheidungstabelle_rbac_zugriffsregeln_idm as pruefe,
)
from src.domain.services import (  # noqa: E402
    GeschaeftsworkflowJoinerMoverLeaverJmlUseCase,
)

# ---------------------------------------------------------------- RBAC (ET)


def test_r1_admin_hat_alle_rechte():
    erg = pruefe({"rolle": "admin"})
    assert erg == {"regel_id": "R1", "aktionen": {"access": "crud", "scope": "all"}}


def test_r2_user_nur_eigene_daten():
    erg = pruefe({"rolle": "user"})
    assert erg == {"regel_id": "R2",
                   "aktionen": {"access": "own_data", "scope": "own+roles-read"}}


def test_r3_viewer_nur_lesen():
    erg = pruefe({"rolle": "viewer"})
    assert erg == {"regel_id": "R3", "aktionen": {"access": "read", "scope": "all"}}


def test_r4_anderes_kein_zugriff():
    erg = pruefe({"rolle": "gast"})
    assert erg == {"regel_id": "R4", "aktionen": {"access": "deny", "scope": None}}


def test_rbac_leerer_input_faengt_else():
    # fehlende rolle -> else/kein zugriff deterministisch
    erg = pruefe({})
    assert erg["aktionen"]["access"] == "deny" or erg["regel_id"] is None


# ---------------------------------------------------------------- Entities


def test_user_modell_pii_felder():
    u = User(id="u1", name="Julian", email_encrypted="c2VhbGVk",
             email_bidx="b06c", role="admin", status="active")
    assert u.id == "u1" and u.email_encrypted == "c2VhbGVk"
    assert u.role == "admin" and u.status == "active"


def test_role_hat_permissions_liste():
    r = Role(id="r1", name="admin", permissions=["users:crud", "roles:crud"])
    assert r.permissions == ["users:crud", "roles:crud"]


def test_permission_ressource_aktion():
    p = Permission(id="p1", resource="users", action="read")
    assert p.resource == "users" and p.action == "read"


def test_auditlog_details_verschluesselt():
    a = Auditlog(id="a1", user_id="u1", action="join",
                 details_encrypted="envelope")
    assert a.details_encrypted == "envelope"


# ---------------------------------------------------------------- Use-Case


def test_use_case_ausfuehren_jml():
    uc = GeschaeftsworkflowJoinerMoverLeaverJmlUseCase(repo=None)
    import asyncio

    erg = asyncio.run(uc.ausfuehren({"aktion": "join"}))
    assert erg == {"prozess": "Geschaeftsworkflow: Joiner-Mover-Leaver (JML)"}


# ---------------------------------------------------------------- PII-Vault


def test_pii_email_encryption_roundtrip():
    from src.compliance.pii_vault import decrypt_field, encrypt_field

    from cryptography.hazmat.primitives.ciphers.aead import AESGCM \
        as _A  # noqa: F401
    import os

    schluessel = os.urandom(32)
    klar = "julian.dodenhoff@gmx.de"
    sealed = encrypt_field(klar, schluessel)
    assert sealed != klar and ":" not in sealed
    assert decrypt_field(sealed, schluessel) == klar


def test_pii_blind_index_deterministisch():
    import os

    from src.compliance.pii_vault import blind_index

    salt = os.urandom(32)
    assert blind_index("yvonne@test.de", salt) == \
        blind_index("yvonne@test.de", salt)
    assert blind_index("yvonne@test.de", salt) != \
        blind_index("harald@test.de", salt)


def test_pii_nonce_unterschiedlich_pro_wert():
    import os

    from src.compliance.pii_vault import encrypt_field

    schluessel = os.urandom(32)
    assert encrypt_field("a@b.c", schluessel) != \
        encrypt_field("a@b.c", schluessel)
