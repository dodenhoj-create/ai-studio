#!/usr/bin/env python3
"""Temporaerer bcrypt-Reset fuer den Admin-Login im E2E (t_e6bb502e).

Modus:
  reset   — alten passwort_hash in aistudio_test._pw_backup_julian sichern,
            temporaeres Passwort setzen (Julin-Pw-2026!test).
  restore — alten Hash aus der Backup-Tabelle zurueckspielen + Backup droppen.

Laeuft im aistudio-Container (PYTHONPATH=/app, erbt DATABASE_URL).
Gibt KEINE Secrets nach stdout aus.
"""
import asyncio
import os
import sys

import asyncpg
import bcrypt

USER_ID = "143f78e0-dbdf-4639-a3e0-f715dc706dc8"
BACKUP = "aistudio_test._pw_backup_julian"
TEMP_PW = b"Julin-Pw-2026!test"


async def main() -> int:
    modus = sys.argv[1] if len(sys.argv) > 1 else ""
    dsn = os.environ.get("DATABASE_URL", "")
    if not dsn:
        print("FEHLER: keine DATABASE_URL")
        return 2
    conn = await asyncpg.connect(dsn)
    try:
        if modus == "reset":
            await conn.execute(
                f"CREATE TABLE IF NOT EXISTS {BACKUP} AS "
                f"SELECT id, passwort_hash FROM aistudio_test.users "
                f"WHERE id='{USER_ID}'")
            await conn.execute(f"DELETE FROM {BACKUP}")
            await conn.execute(
                f"INSERT INTO {BACKUP} SELECT id, passwort_hash "
                f"FROM aistudio_test.users WHERE id='{USER_ID}'")
            neu = bcrypt.hashpw(TEMP_PW, bcrypt.gensalt(rounds=10)).decode()
            await conn.execute(
                "UPDATE aistudio_test.users SET passwort_hash=$1, verified=true "
                "WHERE id=$2", neu, USER_ID)
            print("OK: Temp-Passwort gesetzt, altes Hash gesichert.")
        elif modus == "restore":
            row = await conn.fetchrow(
                f"SELECT passwort_hash FROM {BACKUP} WHERE id='{USER_ID}'")
            if row is None:
                print("FEHLER: kein Backup gefunden")
                return 3
            await conn.execute(
                "UPDATE aistudio_test.users SET passwort_hash=$1 WHERE id=$2",
                row["passwort_hash"], USER_ID)
            await conn.execute(f"DROP TABLE IF EXISTS {BACKUP}")
            print("OK: altes Passwort-Hash wiederhergestellt.")
        else:
            print("Verwendung: pw_reset.py reset|restore")
            return 1
        return 0
    finally:
        await conn.close()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
