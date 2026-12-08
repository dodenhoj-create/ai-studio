# Architektur: PostgreSQL + MCP

**Objekt-ID:** `konzept-9faed4` | **Typ:** konzept | **Status:** entwurf | **Konzept-Version:** v009

*Automatisch von der Verfeinerungs-Pipeline geschrieben (Konzept-Kreislauf-Hook).*

## Architektur

- **Storage:** PostgreSQL als Knowledge-Store (Pages mit Markdown+Frontmatter, Tags, Links, Timeline-Eintraege, Raw-Data-Blobs); Entity-Identitaetsgruppen verbinden Pages ueber Quellen.
- **Suche:** Hybrid Search - Vektor- (Embeddings) + Keyword- (pg_trgm/FTS) Suche mit RRF-Fusion; Multi-Query-Expansion optional (teurer Modus).
- **MCP-Server:** Alles als MCP-Tools exponiert (list_pages, get_page, query, capture, remember/recall, extract_entities, ...) - Agenten (Hermes, AI-Studio-Sidecar) nutzen den Store nativ.

## Datenmodell

- `pages` (slug, kind, frontmatter, deleted_at), `tags`, `links` (graph), `timeline` (Events), `takes` (typisierte Claims: fact/take/bet/hunch mit Gewicht fuer Kalibrierung).
- Raw-API-Responses als `raw_data` am Page-Objekt (Reproduzierbarkeit).

## Betrieb

- Eigener Container/Service am Hermes-Host; MCP-Zugriff ueber Tool-Registry.
- Backup via Postgres-Dump; Schema-Packs (Bundled + User-Installiert) als konfigurierbare Typen-Ebene.

## Integration

- Der AI-Studio-Sidecar kann gBrain als Langleben-Kontextspeicher nutzen (Projekt-Chat -> capture/query) — Perspektive: Wissenserhalt ueber Projekte hinweg.

## Status

Konzept-Objekt (gBrain-Projekt): Kernbausteine (Pages, Hybrid Search, MCP) produktiv; Chronicle/Schema-Packs im Ausbau.
