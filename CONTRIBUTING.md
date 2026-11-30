# Beitragen zu Julyve AI Studio

Danke für dein Interesse, Julyve AI Studio weiterzuentwickeln! Bugfixes,
Features, Tests und Dokumentation sind willkommen.

## Wie du beitragen kannst

1. **Issue öffnen** — Bug oder Feature-Wunsch? Nutze die Vorlage in
   `.github/ISSUE_TEMPLATE.md`. Größere Änderungen bitte zuerst als Issue
   besprechen, bevor Zeit in einen PR fließt.
2. **Pull Request vorbereiten** — Fork/Branch anlegen
   (`fix/kurzbeschreibung` oder `feature/kurzbeschreibung`), Änderungen
   implementieren.
3. **PR einreichen** — Nutze die Vorlage `.github/PULL_REQUEST_TEMPLATE.md`
   und verweise auf das zugehörige Issue (#Nr).

## Code-Style

- **Python:** Formatierung mit **Black**; sprechende Namen, Typ-Hinweise,
  Docstrings für Router und Generatoren.
- **TypeScript:** Formatierung mit **Prettier**; ESLint-regelkonform, so
  wenige `any` wie möglich.

Formatierung vor jedem Pull Request ausführen — gemischtes Formatieren
sieht man dem Diff an, nicht der Absicht.

## Test-Workflow (Test-first)

Alle Änderungen werden **test-first im Test-Container** entwickelt — nie
direkt in `prod/`:

1. Container hochfahren: `cd test && docker compose up -d` (Port 8081).
2. **Zuerst einen Test schreiben**, der das neue Verhalten beschreibt oder
   den Bug reproduziert (RED).
3. Implementierung ergänzen, bis der Test grün ist (GREEN), dann
   Refactor.
4. Gesamte Suite laufen lassen, nicht nur den einzelnen Test — der
   Backend-Testbestand lebt in `test/app/backend/tests/` (`pytest` im
   Container unter `/app/backend`), E2E-Skripte liegen unter
   `test/app/backend/tests/e2e_*` und `test/app/frontend/e2e_*.cjs`.
5. Frontend-Build prüfen: `npm run build` (tsc + vite).
6. Erst mit grünen Tests: PR einreichen.

## Lizenz von Beiträgen

Beiträge werden unter der **Julyve AI Studio License (JASL) v1.0**
veröffentlicht. Mit dem Einreichen eines Pull Requests bestätigst du, dass
du berechtigt bist, den Beitrag unter diesen Bedingungen zu lizenzieren.
Details: [LICENSE](LICENSE).

## Kontakt

Julyve — Architekturbuero fuer KI · **info@julyve.de** · https://julyve.de
