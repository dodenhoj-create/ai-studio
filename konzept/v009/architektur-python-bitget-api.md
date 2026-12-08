# Architektur: Python + Bitget API

**Objekt-ID:** `konzept-e1a643` | **Typ:** konzept | **Status:** entwurf | **Konzept-Version:** v009

*Automatisch von der Verfeinerungs-Pipeline geschrieben (Konzept-Kreislauf-Hook).*

## Architektur

- **Sprache:** Python - schnelle Iteration, Datenstack (pandas, ta/pattern-Library) und Cron-Faehigkeit auf dem Host.
- **Market-Access:** Bitget REST API fuer Perpetual Futures (Marktdaten, Positions, Order-Lifecycle); Keys ausschliesslich aus Host-ENV/Keyfile, nie im Code.
- **Strategie-Layer:** Elliott-Wave-Enhanced-Analyse: Swing-Detection, ABC-Corrections, 5-Wave-Impulse, Leading-Reversal-Overlay (RSI-Divergenz) - Version v14.

## Signal-Fluss

1. Kerzen-Daten ziehen (Timeframes fuer Swing-Context).
2. Swing/Pattern-Erkennung -> Score + Konfluenz-Pruefung.
3. Risiko-Modell (Position-Groesse, Stop-Distanz aus Swing-Struktur) -> Order-Parameter.
4. Ausfuehrung + Persistenz von Trades (CSV/State).

## Sicherheits- und Fehlverhalten-Regeln

- Testnet zuerst; Live-Aktivierung mit explizitem Schalter.
- Rate-Limit-Handling, Idempotente Restarts (State-Datei), Panic-Stop bei API-Fehlfrequent.

## Deployment

- Cron-getrieben (siehe Deployment-Konzept): stundenuhrzuegiger Trader-Lauf; Logs/State versioniert.

## Status

Konzept-Objekt (Vibe-Trading-Projekt): v14-Strategie ist die aktive Version; Parameter kommen aus Walk-forward-Optimierung.
