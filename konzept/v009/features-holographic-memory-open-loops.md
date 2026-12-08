# Features: Holographic Memory, Open Loops

**Objekt-ID:** `konzept-ebd147` | **Typ:** konzept | **Status:** entwurf | **Konzept-Version:** v009

*Automatisch von der Verfeinerungs-Pipeline geschrieben (Konzept-Kreislauf-Hook).*

## Features

- **Holographic Memory:** `remember` (Fakt dauerhaft speichern), `recall` (strukturiert zurueckholen), `forget` (Verfall-Protokoll) - Facts mit Quelle statt unstrukturierter Notizen.
- **Open Loops Engine:** Wer wartet auf wen? Promises, Blocked-By, Deadlines - automatische Loop-Erkennung (Mail/Chat), Close/Mute-Verben fuer Aufraeumlogik.
- **Life Chronicle:** Events + Timeline je Tag/Person/Projekt; `on_this_day`, `since`, `last_seen` fuer biografische Persistenz.
- **Schema Packs:** Konfigurierbare Objekt-Typen je Brain (Bundled + installiert), Linting + Coverage-Statistik.
- **Context Packs:** Budgetierte Kontext-Buendel fuer Sessions (Kern-Fakten + frische Timeline + offene Loops).

## MCP-Fassade

Alle Features als Tools: `mcp__gbrain__capture`, `remember/recall`, `open_loops`, `chronicle_*`, `context_pack`, `takes_*` (Kalibrierung via Brier-Score).

## Betrieb

- Persistenz im gBrain-Postgres; Loops-Chronik append-only.
- Kalibrierungs-Scorecard macht Bets/Ratings pruefbar (was wurde versprochen, was eingetreten).

## Status

Konzept-Objekt (Features-Ebene unter gBrain): Memory + Loops produktiv im Hermees-Alltag; Life Chronicle/Calibration im Rollout.
