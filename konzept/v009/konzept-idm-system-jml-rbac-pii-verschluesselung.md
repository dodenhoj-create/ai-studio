# Konzept: IDM-System (JML + RBAC + PII-Verschluesselung)

**Objekt-ID:** `konzept-c4e3e9` | **Typ:** konzept | **Status:** verfeinert | **Konzept-Version:** v009

*Automatisch von der Verfeinerungs-Pipeline geschrieben (Konzept-Kreislauf-Hook).*

## Zielbild

Julyve-internes IDM-System als Modernisierung des AVS-Zugriffsmodells: moderne Web-Anwendung mit eigenem Identity-Management (JML + RBAC + PII-Verschluesselung) fuer die Nutzer Julian, Yvonne, Harald.

## Architektur

- **Stack:** FastAPI + PostgreSQL + Redis (wie AI Studio selbst) - Multi-Workspace-Pattern mit RLS.
- **PII-Verschlüsselung:** Migration 0020 - E-Mail/Name AES-256-GCM-verschlüsselt (`email_encrypted`, `name_encrypted`) + deterministischer Blind-Index (`email_bidx`) fuer Login-Lookups; KEK aus KMS.
- **Auth:** JWT-Login, Refresh-Handling, SSO-Fassade Richtung AI Studio (IDM JWKS). Studio-HS256-Tokens sind bewusst NICHT IDM-gueltig (401 korrekt).

## JML-Prozesse

- **Joiner:** Nutzer anlegen (Register-API; direkter SQL-Insert mit Klartext-Spalten schlaegt fehl nach 0020).
- **Mover:** Rollen-/Zugriffs-Aenderungen, Abteilungswechsel.
- **Leaver:** Deaktivierung statt Loeschen (Audit-Regel), Objekt-Berechtigungen aufräumen.

## RBAC-Rollen

admin / user / viewer - Zugriffsmatrix als Entscheidungstabelle (1 Regel = 1 Test), enforced auf API-Ebene (`_pruefe_zugriff`).

## API (Auszug)

- `/api/auth/*` (register/login/me/verify), `/api/users/*` (JML-Operationen), Rollen-Endpoint, Audit-Log.

## Deployment

- Test zuerst: `avs-neo`/aistudio-Test-Stack, DB `postgresdb_test` (Schema julyve_enterprise + Workspace-Schemata); Prod nach Verifikation.

## Status

Bestehendes AVS-Neo-Konzept: IDM-Kern produktiv (Register/Login/PII), JML-Audio und weitere Workflows im Ausbau.
