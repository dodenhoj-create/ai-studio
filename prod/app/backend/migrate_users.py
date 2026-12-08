# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Migration: users.json → PostgreSQL users-Tabelle (Phase 2.3, §19.9).

Idempotent: Liest die bestehende users.json (KI_DATA_DIR/data/users.json)
und INSERTiert jeden User per COPY-friendly INSERT ... ON CONFLICT DO
NOTHING. Kann beliebig oft laufen — bereits vorhandene IDs/Emails werden
NICHT überschrieben (ON CONFLICT (id) DO NOTHING).

Verwendung (im Container):
    docker exec aistudio-test python -m backend.migrate_users
oder mit Pfad-Override:
    KI_USERS_JSON=/pfad/users.json python -m backend.migrate_users

Dry-Run (Zeigt, was importiert würde):
    python -m backend.migrate_users --dry-run
"""
import argparse
import json
import os
import sys

# --- asyncpg braucht einen laufenden Loop: eigener Mini-Loop (asyncio.run)
import asyncio

from .config import DATA_DIR

USERS_FILE_DEFAULT = DATA_DIR / "users.json"


def _users_aus_json(pfad) -> list[dict]:
    """users.json lesen (identisches Format zu auth._lade_users)."""
    if not pfad.is_file():
        print(f"KEINE users.json gefunden unter: {pfad}")
        print("Nichts zu migrieren — Exit 0.")
        sys.exit(0)
    daten = json.loads(pfad.read_text(encoding="utf-8"))
    return daten.get("users", [])


async def _migrate(users: list[dict], dry_run: bool = False) -> tuple[int, int]:
    """User in die PostgreSQL-Tabelle übertragen.

    Returns: (importiert, uebersprungen)
    """
    import asyncpg

    from . import config, database
    _T_USERS = (f'"{config.PG_SCHEMA}".users'
                if getattr(config, "PG_SCHEMA", "") else "users")

    if not database.DATABASE_URL:
        print("DATABASE_URL nicht gesetzt — Migration nur sinnvoll mit PG.")
        print("Setze DATABASE_URL (docker-compose environment) und starte den")
        print("Container neu, dann diese Migration nochmal laufen lassen.")
        sys.exit(1)

    from . import user_pii  # noqa: E402  (PII-Vault: AES-256-GCM + Blind-Index)

    con = await asyncpg.connect(database._dsn())
    try:
        if config.PG_SCHEMA:
            await con.execute(f'SET search_path TO "{config.PG_SCHEMA}", public')
        # Migration 0020: verschluesselte INSERTs, sobald die Spalten existieren.
        spalten_encrypted = await database.pii_migration_fertig()
        importiert = 0
        uebersprungen = 0
        for u in users:
            subscription = u.get("subscription")
            sub_json = json.dumps(subscription) if subscription else None
            if dry_run:
                print(f"[dry-run] Würde importieren: id={u.get('id')} "
                      f"email={u.get('email')} rolle={u.get('rolle')}")
                importiert += 1
                continue
            row = await con.fetchrow(
                f"SELECT id FROM {_T_USERS} WHERE id = $1", u.get("id"))
            if row is not None:
                uebersprungen += 1
                continue
            # Duplikatpruefung ohne Klartext: Blind-Index (Migration 0020),
            # Legacy-Fallback auf email_plain solange die Spalte existiert.
            bidx = user_pii.blind_index(u.get("email"))
            email_row = await con.fetchrow(
                f"SELECT id FROM {_T_USERS} WHERE email_bidx = $1", bidx)
            if email_row is None and not spalten_encrypted:
                email_row = await con.fetchrow(
                    f"SELECT id FROM {_T_USERS} WHERE email_plain = $1",
                    u.get("email"))
            if email_row is not None:
                print(f"  überspringe {u.get('email')}: Email existiert bereits "
                      f"(unter id={email_row['id']}) — ON CONFLICT-Logik")
                uebersprungen += 1
                continue
            if spalten_encrypted:
                pii = user_pii.encrypt_user_fields(
                    str(u.get("email") or ""), str(u.get("name") or ""))
                await con.execute(
                    f"""
                    INSERT INTO {_T_USERS} (id, name_encrypted, email_encrypted,
                                       email_bidx, passwort_hash, rolle,
                                       verified, verify_token, created_at,
                                       subscription)
                    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
                    """,
                    u.get("id"), pii["name_encrypted"], pii["email_encrypted"],
                    pii["email_bidx"], u.get("passwort_hash"),
                    u.get("rolle", "editor"),
                    bool(u.get("verified", False)), u.get("verify_token"),
                    u.get("created_at"), sub_json)
                importiert += 1
                print(f"  importiert (verschluesselt): id={u.get('id')} "
                      f"email={u.get('email')}")
            else:
                # Legacy-Zeitraum (Migration 0020 noch offen): Klartext-INSERT,
                # der Startup-Backfill verschluesselt die Zeile anschliessend.
                await con.execute(
                    f"""
                    INSERT INTO {_T_USERS} (id, name, email, passwort_hash, rolle,
                                       verified, verify_token, created_at,
                                       subscription)
                    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
                    """,
                    u.get("id"), u.get("name"), u.get("email"),
                    u.get("passwort_hash"), u.get("rolle", "editor"),
                    bool(u.get("verified", False)), u.get("verify_token"),
                    u.get("created_at"), sub_json)
                importiert += 1
                print(f"  importiert: id={u.get('id')} email={u.get('email')}")
        return importiert, uebersprungen
    finally:
        await con.close()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="users.json → PostgreSQL (idempotent, ON CONFLICT DO NOTHING)")
    parser.add_argument("--dry-run", action="store_true",
                        help="Zeigt die Aktion, ohne zu schreiben")
    parser.add_argument("--pfad", default=os.environ.get("KI_USERS_JSON", ""),
                        help="users.json-Pfad-Override (Standard: KI_DATA_DIR)")
    args = parser.parse_args()

    pfad = args.pfad or USERS_FILE_DEFAULT
    users = _users_aus_json(pfad)
    print(f"Found {len(users)} users in {pfad}")

    if not users:
        print("Kein User vorhanden — nichts zu tun.")
        sys.exit(0)

    importiert, uebersprungen = asyncio.run(_migrate(users, args.dry_run))
    print(f"FERTIG: {importiert} importiert, {uebersprungen} übersprungen "
          f"(idempotent — mehrfach lauffähig)")
    if not args.dry_run:
        print("Verifikation:")
        print("  docker exec postgres_db psql -U postgres -d postgresdb_prod "
              "-c 'SELECT id, email, rolle FROM "
              "(SELECT * FROM ki_entwicklung_test.users) t;'")


if __name__ == "__main__":
    main()