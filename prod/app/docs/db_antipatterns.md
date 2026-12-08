# DB-Anti-Patterns — Referenz für die Code-Generierung

Gepflegte Liste bekannter Datenbank-Anti-Patterns, die der Code-Generator
(Backend-Generierung, §18.9) **nicht erzeugen** darf. Jeder Eintrag folgt
dem Schema: Symptom → Falsch → Richtig → Generator-Regel.

Provenienz: AVS-Migration (Access→SQLite/FastAPI); die Muster sind generisch
und gelten für alle generierten Backends dieses Repos. Umsetzung der
einzelnen Muster als wiederverwendbare Templates:

- Soft-Delete/Booleans → `app/backend/soft_delete_template.py` (§16.7)
- Legacy-PKs/Upsert → `app/backend/legacy_schema_workaround.py` (§18.10.1)
- VBA-verifizierte Migration der Geschäftslogik → `app/backend/vba_migration_template.py` (§18.9.7)

---

## AP-01: `last_insert_rowid()` auf falscher Connection

**Symptom:** INSERT legt den Satz an, aber die ermittelte ID ist `0` (oder
— schlimmer — die einer fremden Zeile). Folgetabellen verlinken ins Leere.

**Ursache:** `last_insert_rowid()` ist in SQLite **verbindungsbezogen**.
Ruft der generierte Code `SELECT last_insert_rowid()` über eine *neue*
Connection ab (frisches `sqlite3.connect()` im Handler, Connection-Pool,
zweiter Kontext), kennt diese Connection den INSERT nicht → 0.

**Falsch:**

```python
execute('INSERT INTO "tblTeil" ("strName") VALUES (?)', (name,))
row = query_one('SELECT last_insert_rowid() AS id')   # fremde Connection!
teil_id = row["id"]                                    # → 0
```

**Richtig:** `cursor.lastrowid` unmittelbar nach dem INSERT auf demselben
Cursor lesen (dieselbe Verbindung, dieselbe Transaktion):

```python
from database import get_db
with get_db() as conn:
    cursor = conn.execute(
        'INSERT INTO "tblTeil" ("strName") VALUES (?)', (name,))
    teil_id = cursor.lastrowid          # gleiche Connection → korrekt
```

**Generator-Regel:** Auto-Increment-PK-Werte liest der Generator ausschließlich
aus `cursor.lastrowid` direkt nach dem INSERT; das SQL-Literal
`last_insert_rowid()` darf in generiertem Code nicht vorkommen.

---

## AP-02: SQL-Injection über dynamische Spalten-/Tabellennamen

**Symptom:** Sortier- oder Filterparameter aus der API landen ungeprüft als
Identifikator im SQL — String-Parameter fluten in `ORDER BY …`/Spaltenlisten
hinein und können SQL umbiegen.

**Falsch:**

```python
rows = query_all(f'SELECT * FROM "tblTeil" ORDER BY "{sort_by}"')  # sort_by aus Request
```

**Richtig:** Identifikatoren nur aus einer Whitelist, Benutzereingaben
ausschließlich als Bind-Parameter (`?`):

```python
VALID_SORT_COLS = {"strName", "dateAfoRecorded"}      # generatordefiniert
if sort_by not in VALID_SORT_COLS:
    sort_by = "strName"                                # Fallback-Default
rows = query_all(
    f'SELECT * FROM "tblTeil" ORDER BY "{sort_by}" LIMIT ? OFFSET ?',
    (page_size, offset),
)
```

**Generator-Regel:** jeder dynamische Identifikator (Spalte, Tabelle, Sortier-
richtung) stammt aus einer generatordefinierten Whitelist; Werte immer als
`?`-Parameter. Aufsteigend/absteigend nie als String vom Request übernehmen —
auch `sort_dir` wird auf `ASC|DESC` normalisiert.

---

## AP-03: Booleans inkonsistent gespeichert (`"True"`/`"False"` vs. 1/-1/0)

**Symptom:** Filter `WHERE boolActive = 1` findet Zeilen nicht, obwohl sie
aktiv sind; die API liefert Strings statt bools; nach der Migration liegen
gemischte Formate in einer Spalte (`"True"`, `1`, `-1`, `0`, `"False"`).

**Ursache:** Access-Migrationen exportieren Ja/Nein-Felder als Strings
(`"True"/"False"`), VBA selbst behandelt True als `-1` — der generierte
Code muss mit allen Formen umgehen können, statt einen zu unterstellen.

**Richtig:** eine zentrale Konvertierung und ein Where-Fragment, das alle
Speicherformen abdeckt (Templates: `soft_delete_template.py`,
`normalisiere_boolean()` / `sql_liste_where()`):

```python
# Aktiv-Filter über alle Legacy-Speicherformen (OR-Kette):
WHERE_AKTIV = '("boolActive" = \'True\' OR "boolActive" = 1 OR "boolActive" = -1)'
```

**Generator-Regel:** boolesche Filter matchen nie nur einen einzigen
Literalwert. Neue generierte Schemas erzwingen `INTEGER 0/1` (DDL-Fragment
`sql_bool_spalte()`); bei Legacy-Schemas gilt die OR-Kette über die
bekannten Formen. Boolesche Werte werden nur über die zentralen Helper
gelesen/geschrieben, nie inline konvertiert.

---

## AP-04: Connection-Leaks (offene Handles)

**Symptom:** `sqlite3.OperationalError: database is locked` nach einem
Fehler im vorherigen Request; unter Windows halten offene Handles die
DB-Datei fest — Kopier-/Rebuild-Schritte des Tests (§16.6, DB-Kopie) und
des Deployments scheitern.

**Falsch:**

```python
conn = sqlite3.connect(DB_PATH)
rows = conn.execute(sql, params).fetchall()   # kein close, besonders bei Exceptions
```

**Richtig:** die Connection immer über einen Contextmanager holen
(fabrikverwaltet mit `closing` + Commit/Rollback) oder `with` auf die
von der DB-Schicht bereitgestellte Factory: 

```python
from contextlib import closing

def get_db():
    conn = sqlite3.connect(DB_PATH)
    return closing(conn)  # schließt garantiert auch bei Exceptions
# im Router:
with get_db() as conn:
    conn.execute(sql, params)
    conn.commit()
```

**Generator-Regel:** generierte Endpunkte holen die Connection ausschließlich
über den `get_db()`-Contextmanager der DB-Schicht — nie direkt
`sqlite3.connect()` im Endpoint-Code. Schreiboperationen committen im
`with`-Block; bei Ausnahme rollt der Contextmanager zurück/closed.

---

## Erweiterung der Liste

Neue Erkenntnisse (Bug im generierten Code, Review-Befund, Import-Fall)
ergänzen die Liste mit gleichem Schema (Symptom → Falsch → Richtig →
Generator-Regel) und verweisen ggf. auf ein Template, das das korrekte
Muster implementiert.