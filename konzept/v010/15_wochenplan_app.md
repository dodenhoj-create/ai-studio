# Konzept: Wochenplan — Kollaborativer Essensplaner & Einkaufsliste

**Version:** 0.1 (Brainstorm)
**Datum:** 25. November 2026
**Autoren:** Julian Dodenhoff + Hermes Agent
**Plattform:** Julyve AI Studio (Test-Container, aistudio-test:8081)
**Status:** Konzept zur Diskussion

---

## 1. Vision & Ziel

Eine Web-App (PWA) für Haushalte, die ihren wöchentlichen Essensplan kollaborativ planen und daraus automatisch eine intelligente Einkaufsliste generieren wollen — offline-fähig zum Einkaufen, mit einfacher Check-Off-Interaktion.

**Zielgruppe:** Familien/Paare, die gemeinsam planen und einkaufen (primär: Julian & Yvonne).

**Kern-Value:** Vom Rezept zur Einkaufsliste in 3 Klicks — ohne Grundzutaten, mit Mengen-Aggregation, offline beim Einkaufen.

---

## 2. Core Features

### 2.1 Rezeptverwaltung
- **Rezept-Bibliothek:** Eigene Rezepte anlegen (Name, Zutaten, Zubereitung, Bild, Portionen, Tags)
- **Chefkoch-Import:** Rezept-URL von chefkoch.de einfügen → App scraped automatisch Name, Zutaten, Zubereitung, Bild, Bewertung, Zeit, Tags via JSON-LD (mit Obscura Browser, ~1s pro Rezept)
- **Rezept-Suche:** Nach Name, Tag, Zutat, Zeit filtern
- **Favoriten:** Häufig gekochte Rezepte markieren

### 2.2 Wochenplan (Kalender)
- **Wochen-Grid:** 7 Tage × Mahlzeiten (konfigurierbar: Frühstück/Mittag/Abend oder nur Abend)
- **Drag & Drop:** Rezepte per Drag&Drop auf Tage ziehen
- **Multi-User Real-Time:** Julian und Yvonne sehen Änderungen live (WebSocket-Sync)
- **Konflikt-Lösung:** Letzter Schreibgewinnt + visuelle Anzeige wer was geändert hat
- **Portionen-Anpassung:** "Kochen für 4 statt 2" → Zutatenmengen werden automatisch skaliert

### 2.3 Einkaufsliste (automatisch generiert)
- **Auto-Generierung:** Aus allen Rezepten der Woche → eine konsolidierte Einkaufsliste
- **Mengen-Aggregation:** 2 Rezepte brauchen je 500g Tomaten → Liste zeigt "1000 g Tomaten"
- **Grundzutaten-Filter:** Salz, Pfeffer, Öl, Butter, Zucker, Essig, Wasser etc. werden automatisch ausgeblendet (konfigurierbare Liste pro Haushalt)
- **Kategorisierung:** Einkaufsliste nach Supermarkt-Sektionen gruppiert (Obst/Gemüse, Milchprodukte, Fleisch, etc.)
- **Manuelle Anpassung:** Zutaten hinzufügen, ändern, löschen
- **Mengen-Einheiten:** Intelligent zusammenfassen (2× 200ml Sahne → 400ml Sahne)

### 2.4 Einkaufs-Modus (Offline PWA)
- **Offline-fähig:** Service Worker cached die Einkaufsliste — funktioniert ohne Internet im Supermarkt
- **Einprägsame Icons:** Jede Zutat hat ein Icon (Emoji oder generiertes Bild)
- **Check-Off:** Tippe auf Icon → Zutat ist im Warenkorb → Eintrag wird durchgestrichen + ausgeblendet
- **Progress-Anzeige:** "12 von 23 Artikeln erledigt"
- **Sync bei Reconnect:** Wenn online wieder → synced mit dem anderen Nutzer ("Julian hat 12 Artikel erledigt")

### 2.5 Multi-User & Haushalt
- **Haushalt-Modell:** Ein Haushalt = 2+ Nutzer teilen Rezepte, Essensplan und Einkaufsliste
- **Rollen:** Beide Nutzer sind gleichberechtigt (kein Admin/Viewer-Distinktion)
- **Real-Time Sync:** WebSocket-basiert, Änderungen erscheinen sofort beim anderen Nutzer
- **Benachrichtigungen:** "Yvonne hat Spaghetti Bolognese für Mittwoch hinzugefügt"

---

## 3. Bring! App Integration

**Option A — Bring! Deep Link Export (empfohlen):**
- Einkaufsliste als Bring!-Deep-Link exportierbar (`bring!://items?...`)
- Nutzer kann in Bring! weiterarbeiten (Bring hat gute Offline-Funktionen und Kategorisierung)
- Wochenplan-App fokussiert auf Planung + Generierung, Bring! auf das Einkaufen

**Option B — Eigene Einkaufs-UI (PWA):**
- Vollständige Offline-Einkaufsliste in der App selbst
- Keine Bring!-Abhängigkeit
- Mehr Entwicklungsaufwand für Offline-Sync + Icon-System

**Empfehlung:** Option A für MVP (schneller, weniger Code), Option B als spätere Erweiterung.

---

## 4. Technische Architektur (v009-konform)

### 4.1 3-Schichten Clean Architecture

```
┌─────────────────────────────────────────────────┐
│ INTERFACE LAYER (React PWA + Vite)              │
│  - Wochenkalender (Drag&Drop)                    │
│  - Rezept-Bibliothek + Suche                    │
│  - Einkaufsliste (Offline Service Worker)       │
│  - Bring! Export Button                           │
└────────────────────┬────────────────────────────┘
                     │ REST API + WebSocket
┌────────────────────▼────────────────────────────┐
│ DOMAIN LAYER (Python Use Cases)                  │
│  - RezeptVerwalten (CRUD + Chefkoch-Import)      │
│  - WochenplanErstellen (Kalender-Logik)         │
│  - EinkaufslisteGenerieren (Aggregation+Filter)  │
│  - GrundzutatenFiltern (kategorisierung)         │
└────────────────────┬────────────────────────────┘
                     │ asyncpg
┌────────────────────▼────────────────────────────┐
│ INFRASTRUCTURE LAYER (PostgreSQL + Redis)     │
│  - recipes, meal_plans, shopping_lists, households  │
│  - WebSocket-Sync via Redis Pub/Sub             │
│  - Chefkoch-Scraper via Obscura (CDP)           │
└─────────────────────────────────────────────────┘
```

### 4.2 Datenmodell

```sql
-- Haushalt (Multi-User)
households (id, name, created_at)
household_members (household_id, user_id, role)

-- Rezepte
recipes (
  id, household_id, name, description, image_url,
  source ('custom'|'chefkoch'), source_url,
  servings, prep_minutes, cook_minutes,
  tags TEXT[], created_by, created_at
)

recipe_ingredients (
  id, recipe_id, name, amount NUMERIC(10,2),
  unit, category ('basic'|'produce'|'dairy'|'meat'|'bakery'|'other'),
  is_basic BOOLEAN DEFAULT FALSE
)

recipe_instructions (
  id, recipe_id, position, text
)

-- Wochenplan
meal_plans (
  id, household_id, week_start_date,
  -- JSONB: { "monday": {"dinner": recipe_id}, ... }
  days JSONB DEFAULT '{}'
)

-- Einkaufsliste
shopping_lists (
  id, household_id, week_start_date,
  items JSONB, -- [{name, amount, unit, category, icon, checked, checked_by}]
  generated_at, updated_at
)

-- Grundzutaten (konfigurierbar pro Haushalt)
basic_ingredients (
  id, household_id, name, -- "Salz", "Pfeffer", "Öl", ...
  is_default BOOLEAN DEFAULT TRUE
)
```

### 4.3 API Endpoints

| Method | Path | Beschreibung |
|--------|------|-------------|
| GET | `/api/recipes` | Rezept-Liste (mit Filter) |
| POST | `/api/recipes` | Rezept anlegen |
| POST | `/api/recipes/import` | Chefkoch-URL importieren (Obscura Scrap) |
| GET | `/api/recipes/{id}` | Rezept-Details |
| PUT | `/api/recipes/{id}` | Rezept bearbeiten |
| DELETE | `/api/recipes/{id}` | Rezept löschen |
| GET | `/api/mealplan/{week}` | Wochenplan abrufen |
| PUT | `/api/mealplan/{week}` | Wochenplan speichern |
| POST | `/api/shoppinglist/generate` | Einkaufsliste aus Wochenplan generieren |
| GET | `/api/shoppinglist/{week}` | Einkaufsliste abrufen |
| PUT | `/api/shoppinglist/{week}` | Items bearbeiten (add/delete/check) |
| GET | `/api/shoppinglist/{week}/export/bring` | Bring! Deep-Link generieren |
| WS | `/ws/sync` | Real-Time Sync (WebSocket) |

### 4.4 Offline-Architektur (PWA)

```
┌──────────────────────────────────────────────────┐
│ BROWSER (Mobile)                                 │
│  ┌──────────────┐  ┌──────────────────────────┐  │
│  │ React UI     │  │ Service Worker           │  │
│  │ (Einkaufsmodus)│  │ - Cache Einkaufsliste    │  │
│  │              │  │ - Offline Check-Off      │  │
│  │              │  │ - Background Sync         │  │
│  └──────────────┘  └───────────┬──────────────┘  │
│                               │ IndexedDB            │
│                               │ {items, checked, ts}    │
└───────────────────────────────┼──────────────────────┘
                                │ HTTP/WS when online
┌───────────────────────────────▼──────────────────────┐
│ BACKEND (FastAPI)                                  │
│  - WebSocket Push bei Änderungen                   │
│  - Background Sync Queue (Redis)                    │
└────────────────────────────────────────────────────┘
```

### 4.5 Chefkoch-Scraping Pipeline

```
User fügt URL ein
  → POST /api/recipes/import {url: "chefkoch.de/rezepte/..."}
  → Backend startet Obscura fetch (CDP, ~1s)
  → Parse JSON-LD (@graph → Recipe)
  → Extrahiere: name, recipeIngredient, recipeInstructions, image, aggregateRating, prepTime, cookTime, keywords
  → Mappe Zutaten-Kategorien (basic/produce/dairy/meat/...)
  → Speichere in DB (source='chefkoch')
  → Return Rezept an Frontend
```

**Zutaten-Kategorisierung:**
- Automatische Vorschlag durch Keyword-Matching ("Tomate" → produce, "Sahne" → dairy, "Hähnchen" → meat)
- Manuelle Korrektur durch Nutzer
- "Basic"-Erkennung: Salz, Pfeffer, Öl, Butter, Zucker, Essig, Wasser, etc. → is_basic=TRUE → nicht auf Einkaufsliste

---

## 5. UI-Konzept

### 5.1 Ansichten

| Ansicht | Beschreibung |
|---------|-------------|
| **Dashboard** | Aktueller Wochenplan + "Einkaufsliste generieren" Button |
| **Rezept-Bibliothek** | Grid mit Rezeptkarten (Bild, Name, Bewertung, Zig) + Import-Feld |
| **Wochenplan** | 7-Spalten Grid, Drag&Drop, Portionen-Anpassung |
| **Einkaufsliste** | Nach Kategorien gruppiert, Icons, Check-Off, Bring! Export |
| **Einkaufs-Modus** | Fullscreen, große Icons, Tap-to-Check, Progress-Bar |
| **Einstellungen** | Haushalt-Mitglieder, Grundzutaten verwalten, Kategorien |

### 5.2 Zutat-Icons

- **Emoji-basiert** für MVP (🍅 Tomate, 🥕 Karotte, 🍞 Brot, 🥛 Milch, 🍗 Fleisch)
- Auto-Zuordnung durch Keyword-Matching (Tomate → 🍅)
- Fallback: 🛒 (generic shopping icon)
- Später: KI-generierte Icons für komplexe Zutaten

### 5.3 Mobile-First Design

- Touch-optimiert (min. 44px Tap-Targets)
- Large Icons im Einkaufsmodus (min. 80px)
- Swipe-Geste: Links-Wischen = Check-Off, Rechts-Wischen = Löschen
- Bottom Navigation: Plan | Rezepte | Liste | Einstellungen

---

## 6. Multi-User Real-Time Sync

```
Julian (iPhone)          Yvonne (Laptop)
     │                          │
     │ "Spaghetti Mi"           │
     ▼                          │
  WebSocket ──────────────────► WebSocket
     │                          │ (live Update:
     │                          │  "Julian hat Spaghetti
     │                          │   für Mi hinzugefügt")
     │                          │
     │                     "Einkaufsliste
     │                      generieren"
     ▼                          ▼
  Einkaufsliste              Einkaufsliste
  (live synced)              (live synced)
     │                          │
  "12 items checked"           "Julian ist bei
  (offline im Aldi)           Artikel 12/23"
```

---

## 7. Implementierung über AI Studio

Die App wird über das Julyve AI Studio (Test-Container) entwickelt:

1. **Idee im AI Studio** (`⚡ AI Studio`): "Wochenplan" als neues Objekt anlegen
2. **TOGAF-Top-Down-Dekomposition:** Idee → Konzept → Datenmodell → Module → Code
3. **Code-Generierung** via v009 Pipeline (7 Templates)
4. **Deployment** als Docker-Container auf dem A8
5. **Frontend** als separate React-PWA (Vite build, Service Worker)

**Tech-Stack (v009-konform):**
- Backend: Python + FastAPI + asyncpg
- Frontend: React + Vite + TailwindCSS + PWA (Service Worker)
- DB: PostgreSQL (eigenes Schema `wochenplan` oder AI Studio Workspace)
- Real-Time: Redis Pub/Sub + WebSocket
- Scraping: Obscura (Rust Headless Browser)
- Offline: IndexedDB + Background Sync API

---

## 8. Verbindliche Entscheidungen (AD-v010)

| AD # | Frage | Entscheidung | 
|------|------|---------------|
| AD-v010-01 | Bring!-Integration oder eigene UI? | **Eigene UI** (keine Bring!-Abhängigkeit, vollständige Offline-Einkaufsliste in der App) |
| AD-v010-02 | DB-Schema | **Eigene DB** (eigenständiges Schema `wochenplan`, unabhängig vom AI Studio) |
| AD-v010-03 | Mahlzeiten-Modell | **Nur Abendessen** (erweiterbar später) |
| AD-v010-04 | Auth | **Eigener Login** (haushalt-spezifisch, kein AI Studio SSO) |
| AD-v010-05 | Chefkoch-Scraping | **Serverseitig (Obscura)**, on-demand wenn Nutzer URL einfügt |
| AD-v010-06 | Icon-System | **Emojis** für MVP, KI-generierte Icons später |
| AD-v010-07 | Ernährungs-Stats | **Nein** für MVP, Fokus auf Planung + Einkaufen |
| AD-v010-08 | Portionen-Skalierung | **Profil-Einstellung**: Default = keine Änderung, konfigurierbar (2, 4, beliebig) |
| AD-v010-09 | Supermarkt-Kategorien | **Standard-Set** (Obst/Gemüse, Milchprodukte, Fleisch, Backwaren, Tiefkühl, Sonstiges), aber Zutaten auch **frei über Suchfeld hinzufügbar** (ohne Kategorie-Zwang) |
| AD-v010-10 | Chefkoch-Import | **Einmaliger Pre-Launch-Import** durch Hermes (Batch-Scraping vor Go-Live, curated Rezept-Bibliothek) |
| AD-v010-11 | AI Studio Rolle | **AI Studio nur zur Erstellung** der App (v009 Pipeline), danach **eigenständiges Deployment**. Das Projekt dient gleichzeitig als **Testfall für AI Studio** — Verbesserungen werden zurückfließen. |

---

## 9. MVP-Scope (Phase 1)

**Must-Have:**
- Rezept-Bibliothek mit Chefkoch-Import
- Wochenplan (Drag&Drop, nur Abendessen)
- Einkaufsliste auto-generiert (mit Grundzutaten-Filter)
- Einkaufs-Modus (offline, check-off, icons)
- Multi-User (1 Haushalt, 2 Nutzer, real-time sync)
- Bring! Deep-Link Export

**Nice-to-Have (Phase 2):**
- Frühstück/Mittagessen
- Ernährungs-Stats
- KI-generierte Zutat-Icons
- Eigene Einkaufs-UI (ohne Bring!)
- Supermarkt-Routing (Einkaufsliste sortiert nach Gang im Supermarkt)
- Vorratsverwaltung ("habe noch Salami im Kühlschrank")
