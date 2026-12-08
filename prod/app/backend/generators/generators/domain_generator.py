# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Licensed under the Julyve AI Studio License (JASL) v1.0
# Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

"""Domain Layer code generator (konzept v009 12.1.1 + 12.3.1 #5).

``generate_domain(datenmodell_node, prozess_node, entscheidungstabelle_node)``
renders the ``tpl-domain`` default template (Jinja2 scaffolding, overrideable
through the template_override cascade) into the generated software package:

- ``src/domain/entities.py``  Pydantic entities from ``datenmodell``
- ``src/domain/services.py``  use case classes from ``prozess``
- ``src/domain/rules.py``     deterministic 2^n rule functions from
                              ``entscheidungstabelle``
- ``src/domain/ports.py``     Repository ABC interfaces (Ports)

The template carries one ``###-file: <path>`` section per target file;
each section is rendered as an independent Jinja2 template with a context
derived from the Ebene-2 nodes (``build_render_context``).

STRICT no-I/O (konzept 12.1.1 sections 2.2/3): every generated module must
be importable and runnable without any I/O - the AST scan
(``pruefe_ohne_io``) rejects imports of database, network, filesystem,
time/determinism-breaking modules after rendering. Imports from
``interface``/``infrastructure`` layer modules are rejected as well
(dependency rule): the Domain Layer knows nobody. The layer must stay
100 percent lifecycle-free (compliance_floor=False, konzept 12.3.1 #5).

ASCII-only module per project convention.
"""
from __future__ import annotations

import ast
import json
import re
from keyword import iskeyword
from pathlib import Path

from backend import template_override
from backend import template_registry
from .interface_generator import split_sections

__all__ = [
    "DomainGenerationError",
    "TEMPLATE_ID",
    "build_render_context",
    "generate_domain",
    "pruefe_ohne_io",
]

TEMPLATE_ID = "tpl-domain"

#: Die vier Domain-Layer-Ausgabedateien (konzept 12.1.1).
_DOMAIN_PFADE = (
    "src/domain/entities.py",
    "src/domain/services.py",
    "src/domain/rules.py",
    "src/domain/ports.py",
)


class DomainGenerationError(RuntimeError):
    """Raised when a tpl-domain section fails to render, to compile or
    to pass the STRICT no-I/O scan."""


# --------------------------------------------------------------------------
# STRICT no-I/O scan (konzept 12.1.1 sections 2.2/3)
# --------------------------------------------------------------------------

#: Imports, die I/O, Treiber, Umgebung oder Nichtdeterminismus ziehen.
IO_IMPORTED_MODULE_VERBOTEN = frozenset({
    "os", "sys", "io", "pathlib", "shutil", "glob", "tempfile", "random",
    "time", "secrets", "uuid", "socket", "ssl", "subprocess", "ctypes",
    "cffi", "urllib", "urllib3", "http", "requests", "httpx", "aiohttp",
    "ftplib", "telnetlib", "smtplib", "imaplib", "poplib", "sqlite3",
    "psycopg", "psycopg2", "asyncpg", "sqlalchemy", "redis", "pymongo",
    "motor", "boto3", "pickle", "shelve", "dbm",
})

#: Dependency Rule (AD-v009-05): der Domain Layer kennt niemanden.
_VERBOTENE_LAYER = ("interface", "infrastructure")


def pruefe_ohne_io(code: str, datei: str) -> None:
    """AST-Scan: verbietet I/O- und Layer-Imports im generierten Code.

    STRICT no-I/O (konzept 12.1.1): der Domain Layer laesst sich ohne
    Datenbank, Netz oder Dateisystem vollstaendig in-memory verifizieren.
    Wirft DomainGenerationError bei Verletzung.
    """
    try:
        baum = ast.parse(code)
    except SyntaxError as exc:
        raise DomainGenerationError(
            f"tpl-domain rendered invalid Python for {datei}: "
            f"{exc.msg} (line {exc.lineno})"
        ) from exc

    verletzungen: list[str] = []
    for node in ast.walk(baum):
        module: list[str] = []
        if isinstance(node, ast.Import):
            module = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            basis = "." * (node.level or 0) + (node.module or "")
            module = [basis] if basis.strip(".") else []
        for m in module:
            wurzel = m.lstrip(".").split(".")[0]
            if wurzel.lower() in IO_IMPORTED_MODULE_VERBOTEN:
                verletzungen.append(
                    f"I/O import forbidden (konzept 12.1.1 STRICT): '{m}'")
            teile = [t for t in m.lower().split(".") if t]
            for layer in _VERBOTENE_LAYER:
                if layer in teile:
                    verletzungen.append(
                        "dependency rule violated (konzept 12.1.1): domain "
                        f"layer imports '{m}' from '{layer}' layer")
    if verletzungen:
        raise DomainGenerationError(
            f"tpl-domain rendered I/O-bound code for {datei}: "
            + "; ".join(sorted(set(verletzungen))))


# --------------------------------------------------------------------------
# node helpers + text/identifier utilities
# --------------------------------------------------------------------------

_UM_LAUTE = str.maketrans({
    "ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss",
    "Ä": "Ae", "Ö": "Oe", "Ü": "Ue",
})

#: Import-Whitelist wird in tests/test_tpl_domain.py gepflegt; der
#: Generator verbietet via IO_IMPORTED_MODULE_VERBOTEN (Blacklist).
_TYP_MAPPE_DE = {
    "str": "str", "text": "str", "string": "str", "varchar": "str",
    "char": "str",
    "int": "int", "integer": "int", "ganzzahl": "int", "long": "int",
    "bigint": "int",
    "float": "float", "decimal": "float", "double": "float",
    "kommazahl": "float", "number": "float",
    "bool": "bool", "boolean": "bool", "ja_nein": "bool", "flag": "bool",
    "datetime": "datetime", "datum": "datetime", "date": "datetime",
    "zeit": "datetime", "timestamp": "datetime", "ts": "datetime",
    "list": "list[str]", "array": "list[str]",
    "dict": "dict", "json": "dict", "object": "dict",
}

_FELD_DEFAULT = {"int": "= 0", "float": "= 0.0", "bool": "= False"}

_WERT_NORMAL = {
    "-": None, "*": None, "": None, "none": None, "null": None,
    "j": "j", "ja": "j", "yes": "j", "true": "j", "1": "j", "x": "j",
    "n": "n", "nein": "n", "no": "n", "false": "n", "0": "n",
}


def _ascii_sicher(text) -> str:
    """Umlaute transliterieren + auf ASCII druecken (Projektkonvention)."""
    text = str(text or "").translate(_UM_LAUTE)
    return text.encode("ascii", "replace").decode("ascii")


def _slug(text, upper: bool = False) -> str:
    """Identifiersicherer Snake-Slug aus beliebigem Titeltext."""
    basis = _ascii_sicher(text).lower()
    basis = re.sub(r"[^a-z0-9]+", "_", basis).strip("_")
    basis = re.sub(r"_+", "_", basis)
    if not basis:
        basis = "element"
    if basis[0].isdigit():
        basis = "x_" + basis
    while iskeyword(basis):
        basis += "_"
    return basis.upper() if upper else basis


def _klassenname(text) -> str:
    """snake_case -> PascalCase-Klassenname aus sicherem Slug."""
    teile = [t for t in _slug(text).split("_") if t]
    return "".join(t.capitalize() for t in teile) or "Element"


def _python_typ(feldname: str, deklariert=None) -> str:
    """Feldtyp: explizite Deklaration, sonst Namensheuristik."""
    if deklariert is not None:
        schl = str(deklariert).strip().lower()
        if schl in _TYP_MAPPE_DE:
            return _TYP_MAPPE_DE[schl]
        if schl.startswith(("list", "array")):
            return "list[str]"
        if schl.startswith(("dict", "json")):
            return "dict"
        return "str"
    nieder = feldname.lower()
    if (nieder.endswith("_at") or nieder.endswith("_date")
            or nieder in ("datum", "date", "zeit", "timestamp")):
        return "datetime"
    if nieder.endswith("_id") or nieder == "id":
        return "str"
    for wort in ("betrag", "umsatz", "amount", "preis", "price", "summe",
                 "total", "score", "gewicht"):
        if wort in nieder:
            return "float"
    if (nieder.endswith(("_anzahl", "_count", "_nr", "_nummer"))
            or nieder in ("anzahl", "count")):
        return "int"
    return "str"


def _norm_zellwert(wert):
    """ET-Zellwert normalisieren (analog et_validator._norm_wert)."""
    if wert is None:
        return None
    s = str(wert).strip().lower()
    return _WERT_NORMAL.get(s, s)


def _kond_name(text) -> str:
    """Bedingungs-/Aktionsname als sicherer Schluesselstring."""
    return _ascii_sicher(text).strip()


def _json(text) -> str:
    """Benutzer-Text als JSON-String-Literal (ASCII, injection-safe)."""
    return json.dumps(_ascii_sicher(text))


def _knoten(node, erwarteter_typ, argname):
    """Knoten-Dict validieren und (id, titel, data, parent) liefern."""
    if not isinstance(node, dict):
        raise ValueError(f"{argname} must be a node dict, got "
                         f"{type(node).__name__}")
    typ = node.get("type")
    if typ != erwarteter_typ:
        raise ValueError(
            f"{argname}: expected type '{erwarteter_typ}', got '{typ}'")
    data = node.get("data")
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise ValueError(f"{argname}: 'data' must be a dict")
    titel = (node.get("name") or node.get("title")
             or data.get("name") or data.get("titel") or erwarteter_typ)
    return node.get("id"), str(titel), data, node.get("parent")


# --------------------------------------------------------------------------
# render context from the Ebene-2 knowledge-graph artifacts
# --------------------------------------------------------------------------


def _attribute_normalisieren(entitaet: dict, name: str) -> list[tuple[str, str]]:
    """Attributespalten zu (feldname, python_typ) normalisieren.

    Unterstuetzte Formen (blueprint-kompatibel): list[str],
    list[dict {name, typ|type}], dict {feldname: typ}.
    """
    roh = entitaet.get("attribute")
    if roh is None:
        roh = (entitaet.get("attribute_list") or entitaet.get("felder")
               or entitaet.get("entities") or entitaet.get("fields") or [])
    felder: list[tuple[str, str]] = []
    if isinstance(roh, dict):
        for feld, typ in sorted(roh.items()):  # deterministisch
            feld_name = _slug(feld)
            felder.append((feld_name, _python_typ(feld_name, typ)))
        return felder
    if not isinstance(roh, list):
        return felder
    for att in roh:
        if isinstance(att, dict):
            feld = att.get("name")
            if not feld:
                raise ValueError(
                    f"entitaet '{name}': attribute entry without 'name'")
            feld_name = _slug(feld)
            felder.append((
                feld_name,
                _python_typ(feld_name, att.get("typ") or att.get("type")),
            ))
        else:
            feld_name = _slug(att)
            felder.append((feld_name, _python_typ(feld_name)))
    return felder


def _singular(name: str) -> str:
    if len(name) > 3 and name.endswith("s") and not name.endswith("ss"):
        return name[:-1]
    return name


def _beziehungsfelder(beziehungen) -> dict[str, list[str]]:
    """Beziehungsfeldnamen pro Entitaet (1:n, n:1, m:n)."""
    felder: dict[str, list[str]] = {}
    for b in beziehungen or []:
        if not isinstance(b, dict):
            continue
        von, nach = _slug(b.get("von") or ""), _slug(b.get("nach") or "")
        typ = str(b.get("typ") or "")
        if not von or not nach:
            continue
        if "m:n" in typ:
            # m:n: beide Seiten halten Listen von Fremdschluessel-IDs
            felder.setdefault(von, []).append(f"{_singular(nach)}_ids")
            felder.setdefault(nach, []).append(f"{_singular(von)}_ids")
        elif "n:1" in typ:
            # n:1: die 'nach'-Entitaet haelt den FK der 'von'-Entitaet
            felder.setdefault(nach, []).append(f"{_singular(von)}_id")
        else:
            # 1:n (und Default): 'von' haelt die IDs der 'nach'-Entitaeten
            felder.setdefault(von, []).append(f"{_singular(nach)}_ids")
    return felder


def _entitaeten_kontext(data: dict) -> tuple[list[dict], bool]:
    """Entitaeten-Sektion des Kontexts + braucht_datetime-Flag."""
    roh = data.get("entitaeten")
    if roh is None:
        roh = data.get("entities")  # sibling-Konvention (interface_generator)
    if roh is None:
        roh = []
    if not isinstance(roh, list):
        raise ValueError("datenmodell: 'data.entitaeten' must be a list")
    von_nach = _beziehungsfelder(data.get("beziehungen"))
    braucht_datetime = False
    entitaeten: list[dict] = []
    namen: set[str] = set()
    for e in roh:
        name_roh = e.get("name") if isinstance(e, dict) else e
        if not name_roh:
            raise ValueError("datenmodell: entitaet without 'name'")
        name = _slug(name_roh)
        if name in namen:
            raise ValueError(f"datenmodell: duplicate entitaet '{name}'")
        namen.add(name)
        feld_zeilen: list[str] = []
        attribute = _attribute_normalisieren(e, name) if isinstance(e, dict) \
            else []
        for feld, py_typ in attribute:
            if py_typ == "datetime":
                braucht_datetime = True
                feld_zeilen.append(f"{feld}: datetime | None = None")
            elif py_typ in ("list[str]", "dict"):
                default = ("Field(default_factory=list)"
                           if py_typ == "list[str]"
                           else "Field(default_factory=dict)")
                feld_zeilen.append(f"{feld}: {py_typ} = {default}")
            elif py_typ == "str":
                feld_zeilen.append(f'{feld}: {py_typ} = ""')
            else:
                feld_zeilen.append(
                    f"{feld}: {py_typ} {_FELD_DEFAULT[py_typ]}")
        for bf in von_nach.get(name, []):
            feld_zeilen.append(
                f"{bf}: list[str] = Field(default_factory=list)")
        entitaeten.append({
            "class_name": _klassenname(name),
            "name": name,
            "name_json": _json(name),
            "field_lines": feld_zeilen,
        })
    return entitaeten, braucht_datetime


def _bedingungen_namen(bedingungen) -> list[str]:
    """Bedingungsnamen in Datenreihenfolge (blueprint-Schema)."""
    namen = []
    for b in bedingungen:
        if isinstance(b, dict) and b.get("name"):
            namen.append(_kond_name(b["name"]))
        elif isinstance(b, str):
            namen.append(_kond_name(b))
    return namen


def _werte_von(bedingungen, name: str) -> list[str]:
    """Werte-Spalte einer Bedingung (fuer die BEDINGUNGEN-Metadaten)."""
    for b in bedingungen:
        if isinstance(b, dict) and _kond_name(b.get("name", "")) == name:
            return sorted(str(v) for v in (b.get("werte") or []))
    return []


def _norm_wert_sicher(v):
    """Zellwert normalisieren + auf ASCII druecken (None bleibt None)."""
    n = _norm_zellwert(v)
    return _ascii_sicher(n) if isinstance(n, str) else n


def _tabellen_kontext(data: dict, knoten_id, titel: str) -> dict:
    """Entscheidungstabelle -> Kontext fuer eine Regelfunktion."""
    bedingungen = data.get("bedingungen")
    aktionen = data.get("aktionen")
    regeln = data.get("regeln")
    for pflicht, name in ((bedingungen, "bedingungen"),
                          (aktionen, "aktionen"), (regeln, "regeln")):
        if not isinstance(pflicht, list) or not pflicht:
            raise ValueError(
                f"entscheidungstabelle: 'data.{name}' ist Pflicht und muss "
                "eine nicht-leere list sein (konzept data_schema)")
    b_namen = list(dict.fromkeys(_bedingungen_namen(bedingungen)))
    matrize: list[dict] = []
    for i, regel in enumerate(regeln):
        if not isinstance(regel, dict):
            raise ValueError(
                "entscheidungstabelle: regeln entries must be dicts "
                "({id, bedingungen, aktionen})")
        b = {_kond_name(k): _norm_wert_sicher(v)
             for k, v in (regel.get("bedingungen") or {}).items()}
        a = {_kond_name(k): _norm_wert_sicher(v)
             for k, v in (regel.get("aktionen") or {}).items()}
        matrize.append({
            "id": str(regel.get("id") or f"R{i + 1}"),
            "bedingungen": b,
            "aktionen": a,
        })
    aktions_namen = sorted({
        _kond_name(a.get("name")) for a in aktionen
        if isinstance(a, dict) and a.get("name")
    })
    return {
        "const": _slug(titel, upper=True),
        "funktions_name": f"pruefe_{_slug(titel)}",
        "titel_json": _json(titel),
        "id_json": _json(str(knoten_id or "")),
        "bedingungen_json": json.dumps(
            [{"name": n, "werte": _werte_von(bedingungen, n)}
             for n in b_namen],
            sort_keys=True),
        "aktionen_json": json.dumps(aktions_namen, sort_keys=True),
        # repr statt json: None (don't-care) muss als Python-None im
        # generierten Code landen, json wuerde 'null' emittieren. Werte
        # sind ascii-sicher normalisiert, Keys in deterministischer
        # Einfuegereihenfolge -> repr ist deterministisch.
        "regeln_repr": repr(matrize),
    }


def build_render_context(
    datenmodell_node, prozess_node, entscheidungstabelle_node
) -> dict:
    """Derive the Jinja2 context from the Ebene-2 knowledge-graph nodes.

    Naming conventions (deterministic, slug-based):

    - ``entitaeten``: datenmodell ``data.entitaeten`` (``data.entities``
      fallback), field types per explicit declaration or name heuristic;
      ``beziehungen`` are compiled into ``list[str]`` id-collection fields.
    - ``ports``:      one ``Abstract{Entity}Repository`` ABC per entity.
    - ``tabellen``/``regel_funktionen``: entscheidungstabelle
      ``data.bedingungen/aktionen/regeln`` (Pflicht, konzept data_schema)
      -> one ``pruefe_{slug}`` function per table.
    - ``use_cases``:  one ``{Prozess}UseCase`` class per prozess; the rule
      function is compiled into ``ausfuehren`` when the ET node is linked
      to the prozess node via ``parent``.
    """
    dm_id, dm_titel, dm_data, _ = _knoten(
        datenmodell_node, "datenmodell", "datenmodell_node")
    pr_id, pr_titel, pr_data, _ = _knoten(
        prozess_node, "prozess", "prozess_node")
    et_id, et_titel, et_data, et_parent = _knoten(
        entscheidungstabelle_node, "entscheidungstabelle",
        "entscheidungstabelle_node")

    entitaeten, braucht_datetime = _entitaeten_kontext(dm_data)
    tabelle = _tabellen_kontext(et_data, et_id, et_titel)
    tabellen = [tabelle]
    regel_fns = [tabelle["funktions_name"]]

    ports = [{
        "class_name": f"Abstract{e['class_name']}Repository",
        "entity_class": e["class_name"],
        "entity_name": e["name"],
        "entity_name_json": e["name_json"],
    } for e in entitaeten]

    regel_fn_verkoppelt = None
    if et_parent is not None and et_parent == pr_id:
        regel_fn_verkoppelt = regel_fns[0]

    use_cases = [{
        "class_name": f"{_klassenname(pr_titel)}UseCase",
        "titel_json": _json(pr_titel),
        "id_json": _json(str(pr_id or "")),
        "repo_typ": ports[0]["class_name"] if ports else None,
        "rule_fn": regel_fn_verkoppelt,
    }]

    return {
        "datenmodell_titel_json": _json(dm_titel),
        "datenmodell_id": str(dm_id or ""),
        "prozess_titel_json": _json(pr_titel),
        "prozess_id": str(pr_id or ""),
        "braucht_datetime": braucht_datetime,
        "entitaeten": entitaeten,
        "entities_import": ", ".join(e["class_name"] for e in entitaeten),
        "ports": ports,
        "port_names": [p["class_name"] for p in ports],
        "ports_import": ", ".join(p["class_name"] for p in ports),
        "tabellen": tabellen,
        "regel_funktionen": regel_fns,
        "services_rule_fn": regel_fn_verkoppelt,
        "rules_import": ", ".join(regel_fns),
        "use_cases": use_cases,
    }


# --------------------------------------------------------------------------
# generation entry point
# --------------------------------------------------------------------------


def _render_section(section: str, context: dict) -> str:
    """Render one section as an independent Jinja2 template.

    trim_blocks + lstrip_blocks: die tpl-domain Sektionen setzen
    Blocktags auf eigenen Zeilen - so landen keine Leerraum-Restzeilen
    im generierten Code. StrictUndefined fail-fast bei fehlenden Variablen.
    """
    try:
        import jinja2
    except ImportError as exc:  # pragma: no cover - guarded by requirements
        raise DomainGenerationError(
            "jinja2 is required to render tpl-domain scaffolding; add "
            "'jinja2>=3.1' to requirements.txt"
        ) from exc
    environment = jinja2.Environment(
        undefined=jinja2.StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
        autoescape=False,
    )
    try:
        rendered = environment.from_string(section).render(**context)
    except jinja2.TemplateError as exc:
        raise DomainGenerationError(
            f"tpl-domain section failed to render: {exc}"
        ) from exc
    return rendered.strip("\n") + "\n"


def generate_domain(
    datenmodell_node,
    prozess_node,
    entscheidungstabelle_node,
    *,
    tenant_id: str | None = None,
    workspace_id: str | None = None,
    project_id: str | None = None,
    out_dir: str | Path | None = None,
) -> dict[str, str]:
    """Generate the Domain Layer files for one Ebene-2 project segment.

    Resolves ``tpl-domain`` through the template_override cascade
    (tenant/workspace/project scope optional), renders the ``###-file``
    sections with the node-derived context and returns
    ``{relative_path: file_content}``:

    - ``src/domain/entities.py``  Pydantic entities (datenmodell)
    - ``src/domain/services.py``  use case classes (prozess)
    - ``src/domain/rules.py``     deterministic rule functions (ET)
    - ``src/domain/ports.py``     repository ABC interfaces

    STRICT no-I/O: every rendered ``.py`` file must compile AND pass the
    ``pruefe_ohne_io`` AST scan (no database/network/filesystem/time/
    random imports, no interface/infrastructure imports - the Domain Layer
    knows nobody, konzept 12.1.1). With ``out_dir`` the files are
    additionally written below that root (``<out_dir>/src/domain/``).

    Input validation errors (wrong node type, missing ET Pflicht lists)
    raise ``ValueError``; rendering/lint failures raise
    ``DomainGenerationError``.
    """
    context = build_render_context(
        datenmodell_node, prozess_node, entscheidungstabelle_node)

    if template_registry.get_template(TEMPLATE_ID) is None:
        template_registry.register_default_templates()
    resolved = template_override.resolve_template(
        TEMPLATE_ID,
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        project_id=project_id,
    )

    sections = split_sections(resolved["content"])
    fehlend = [p for p in _DOMAIN_PFADE if p not in sections]
    if fehlend:
        raise DomainGenerationError(
            f"tpl-domain bundle misses sections: {fehlend}")
    unbekannt = sorted(set(sections) - set(_DOMAIN_PFADE))
    if unbekannt:
        raise DomainGenerationError(
            f"tpl-domain bundle has unexpected sections: {unbekannt}")

    files: dict[str, str] = {}
    for rel_path, section in sections.items():
        rendered = _render_section(section, context)
        pruefe_ohne_io(rendered, rel_path)  # STRICT no-I/O, konzept 12.1.1
        files[rel_path] = rendered

    if out_dir is not None:
        root = Path(out_dir)
        for rel_path, content in files.items():
            target = root.joinpath(*rel_path.split("/"))
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")

    return files
