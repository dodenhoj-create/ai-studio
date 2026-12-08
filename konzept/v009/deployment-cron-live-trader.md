# Deployment: Cron + Live Trader

**Objekt-ID:** `konzept-3b0792` | **Typ:** konzept | **Status:** entwurf | **Konzept-Version:** v009

*Automatisch von der Verfeinerungs-Pipeline geschrieben (Konzept-Kreislauf-Hook).*

## Laufmodell

- **Cron:** `v14 Trader Hourly` - stundaenhaengiger Lauf des Live-Traders (Signal + Position-Management); Startfenster und Missed-Run-Handling dokumentiert.
- **State:** `v14_state.json` (letzte Analyse, Positions-Context, Parameter-Stand) - nach Crash/Neustart idempotent fortsetzbar.
- **Trade-Log:** `v14_live_trades.csv` (append-only) - Grundlage fuer Reporting und spætere Kalibrierung.

## Umgebung

- Live-Trader laeuft in einem Temp-Verzeichnis (clean workspace pro Lauf, keine zufaelligen Artefakte im Repo).
- Keys/ENV nur im Host-Kontext; Containerisierung bewusst offen (Cron auf Windows-Host ist der stabile Pfad).

## Ueberwachung

- Laufprotokoll je Cron-Tick (Signal, Aktion, Fehler); fehlgeschlagene Laeufe sind sichtbar und werden nicht stumm wiederholt.
- Walk-forward-Parameter werden versioniert eingerollt (kein Editing im Live-Verzeichnis).

## Naechste Schritte

- Telegram/Webhook-Alarm bei Fehllaeufen; monatliche Trade-Review-Route (CSV -> Report).
