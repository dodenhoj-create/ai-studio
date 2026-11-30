//! Unit-Tests für die ltree-Semantik (pure Rust, ohne pyo3-Feature).
//!
//! Deckt die Semantik-Verträge ab, die das Backend erwartet:
//! 1. Parser: gültige/ungültige Pfade, nlevel, Grenzen (31 Ebenen).
//! 2. Subtree: `<@`-Semantik inkl. Root selbst, Mehrfach-Parents (Diamant),
//!    fehlender Root in paths, unbekanntes Root-Label.
//! 3. Ancestors: kürzester zuerst, Indices der Vorfahren, fremde Pfade.
//! 4. depth_sort: (nlevel, ltree-Ordnung, Eingabe-Reihenfolge bei Gleichstand).
//! 5. LCA: gemeinsamer Präfix, kein gemeinsames Label, identische Pfade.
//! 6. is_descendant: Root selbst zählt (SQL-`<@`-Konvention).
//! 7. Store-Abfragen: children_of, deterministische Level-Order.

use julyve_ltree::*;

fn subtree_ids(paths: &[&str], root: &str) -> Vec<u32> {
    let r = subtree(paths, root);
    r.indices
}

fn subtree_texts(paths: &[&str], root: &str) -> Vec<String> {
    let r = subtree(paths, root);
    r.indices
        .iter()
        .map(|&i| paths[i as usize].to_string())
        .collect()
}

// ---------------------------------------------------------------------------
// 1. Parser
// ---------------------------------------------------------------------------

#[test]
fn parser_gueltig_und_nlevel() {
    assert_eq!(parse_ltree("root.a1.b2.c3"), vec!["root", "a1", "b2", "c3"]);
    assert_eq!(nlevel("root.a1.b2.c3"), 4);
    assert_eq!(nlevel("nur_ein_label"), 1);
    assert_eq!(nlevel(""), 0);
    assert_eq!(nlevel("a..b"), 0); // leerer Label-Teil => ungültig
    assert_eq!(parse_ltree("a.B_c9"), vec!["a", "B_c9"]);
}

#[test]
fn parser_label_zeichen() {
    // ltree-Label-Syntax: alphanumerisch + Unterstrich + BINDESTRICH
    // (echter Bestand: "aistudio-prod"). Backend-Input-Regel ([A-Za-z0-9_])
    // ist eine API-Ebene drüber und hier nicht relevant.
    assert_eq!(parse_ltree("root.ws_x.aistudio-prod"), vec!["root", "ws_x", "aistudio-prod"]);
    // Nicht-Label-Zeichen bleiben ungültig: Punkte/Leerzeichen/Umlaute
    assert_eq!(parse_ltree("a.ßb"), Vec::<&str>::new()); // non-ASCII
    assert_eq!(parse_ltree("a. b"), Vec::<&str>::new()); // Leerzeichen
    assert_eq!(parse_ltree("a.b."), Vec::<&str>::new()); // trailing dot
    assert_eq!(parse_ltree(".a"), Vec::<&str>::new()); // leading dot
}

#[test]
fn parser_31_ebenen_grenze() {
    // Engine hat KEINE Ebenen-Obergrenze (DB-Bestand kann tiefer sein als
    // die Backend-INPUT-Regel von 31) — tiefe Pfade werden indexiert.
    let tief: String = (0..40).map(|i| format!("l{}", i)).collect::<Vec<_>>().join(".");
    assert_eq!(nlevel(&tief), 40);
}

// ---------------------------------------------------------------------------
// 2. Subtree
// ---------------------------------------------------------------------------

#[test]
fn subtree_lineare_kette_inkl_root() {
    let paths = vec!["root", "root.a", "root.a.b", "root.a.b.c", "anderes"];
    // SQL: hierarchy_path <@ 'root.a' => root.a, root.a.b, root.a.b.c
    assert_eq!(
        subtree_texts(&paths, "root.a"),
        vec!["root.a", "root.a.b", "root.a.b.c"]
    );
    // relative Tiefen: 0/1/2
    let r = subtree(&paths, "root.a");
    assert_eq!(r.rel_depths, vec![0, 1, 2]);
}

#[test]
fn subtree_root_selbst_und_level_order() {
    let paths = vec!["w.a", "w", "w.a.b", "root", "w.a.c"];
    let r = subtree(&paths, "w");
    let ids = r.indices.clone();
    let texts: Vec<String> = ids.iter().map(|&i| paths[i as usize].to_string()).collect();
    // Level-Order: Wurzel, Tiefe 1 (w.a), dann Tiefe 2 (Kinder von w.a:
    // w.a.b, w.a.c — in Eingabe-Reihenfolge der Child-Entries).
    assert_eq!(texts, vec!["w", "w.a", "w.a.b", "w.a.c"]);
    assert_eq!(r.rel_depths, vec![0, 1, 2, 2]);
}

#[test]
fn subtree_diamant_mehrfach_parent() {
    // "x.y.z" doppelt im Bestand (Mehrfach-Parent-Konstellation):
    // SQL-Liefermenge enthält die Zeile nur einmal (DISTINCT-Zeilen).
    // Eine Zeile je Pfad-Eintrag: zwei Zeilen mit gleichem Text => SQL
    // liefert beide (kein DISTINCT im Backend-Query) — aber die
    // Traversal-Struktur hat EINEN Knoten z (einmal besucht). Der Store
    // traversiert den Graphen: erste Ankunft gewinnt => beide Entries
    // unter w.a? Nein: beide Entries sind Kinder unter "w" mit Label "a"
    // (Duplikat-Paths) => Level-Order enthält beide Eingabe-Indices.
    let paths = vec!["w", "w.a", "w.a.b", "w.a"];
    let r = subtree(&paths, "w");
    // w, beide w.a-Entries, w.a.b (einmal über die erste Ankunft der
    // Kinder-Group des ersten w.a-Entries — die Kinder-Group "w.a" hat
    // die Kinder beider w.a-Entries? Nein: Group-Key der Kette (w,a) ist
    // identisch für beide Entries — entry_child_group identisch =>
    // w.a.b kommt genau einmal (über die erste besuchte Front-Group).
    assert_eq!(r.indices.len(), 4);
    assert_eq!(
        r.indices.iter().map(|&i| paths[i as usize]).collect::<Vec<_>>(),
        vec!["w", "w.a", "w.a", "w.a.b"]
    );
    assert_eq!(r.rel_depths, vec![0, 1, 1, 2]);
}

#[test]
fn subtree_root_fehlt_in_paths() {
    // Root-Pfad existiert selbst nicht als Knoten, aber Kinder schon =>
    // SQL liefert die Kinderzeilen (hierarchy_path <@ ltree ist
    // mengenbasiert über den Präfix-Baum). Engine: Ergebnis beginnt bei
    // den Kindern (virtuelle Präfix-Knoten führen durch).
    let paths = vec!["x.a", "x.a.b", "y"];
    assert_eq!(subtree_texts(&paths, "x"), vec!["x.a", "x.a.b"]);
    assert_eq!(subtree_texts(&paths, "x.a"), vec!["x.a", "x.a.b"]);
}

#[test]
fn subtree_lueckenhafte_zwischenebenen() {
    // DB-Bestand: unter ws_x hängen mehere Zweige, ws_x selbst existiert
    // nicht als Knoten. SQL <@ 'ws_x' liefert beide Zweige — die Engine
    // braucht virtuelle Präfix-Knoten, um den Traversal zu führen.
    let paths = vec!["root.ws_x.A.u1", "root.ws_x.B.u2", "root.ws_y.C.u3"];
    assert_eq!(subtree_texts(&paths, "root.ws_x"), vec!["root.ws_x.A.u1", "root.ws_x.B.u2"]);
    assert_eq!(subtree_texts(&paths, "root.ws_x.A"), vec!["root.ws_x.A.u1"]);
}

#[test]
fn subtree_unbekanntes_label_leer() {
    let paths = vec!["a.b", "a.c"];
    assert!(subtree_ids(&paths, "gibt_es_nicht").is_empty());
    assert!(subtree_ids(&paths, "a.gibts_nicht").is_empty());
}

#[test]
fn subtree_anderer_zweig_faellt_raus() {
    let paths = vec!["root", "root.a", "root.b", "root.a.z", "root.b.z"];
    let r = subtree(&paths, "root.a");
    let texts: Vec<String> = r
        .indices
        .iter()
        .map(|&i| paths[i as usize].to_string())
        .collect();
    assert_eq!(texts, vec!["root.a", "root.a.z"]);
}

#[test]
fn subtree_label_praefix_ist_kein_subtree() {
    // "ab" und "a" sind Labels ohne strukturellen Zusammenhang:
    let paths = vec!["a", "ab", "ab.c", "a.c"];
    assert_eq!(
        subtree_texts(&paths, "a"),
        vec!["a", "a.c"] // "ab"/"ab.c" nicht enthalten
    );
}

// ---------------------------------------------------------------------------
// 3. Ancestors
// ---------------------------------------------------------------------------

#[test]
fn ancestors_kuerzester_zuerst_mit_indices() {
    let paths = vec!["root", "root.a", "root.a.b", "fremd"];
    let r = ancestors(&paths, "root.a.b");
    assert_eq!(r.texts, vec!["root", "root.a"]);
    assert_eq!(r.indices[0], vec![0]); // "root" liegt an Position 0
    assert_eq!(r.indices[1], vec![1]); // "root.a" an Position 1
}

#[test]
fn ancestors_root_hat_keine() {
    let paths = vec!["root", "root.a"];
    let r = ancestors(&paths, "root");
    assert!(r.texts.is_empty() && r.indices.is_empty());
}

#[test]
fn ancestors_pfad_nicht_im_store() {
    // Der Knoten selbst fehlt; Vorfahren, die existieren, bekommen Indices.
    let paths = vec!["root", "root.a"];
    let r = ancestors(&paths, "root.a.unbekannt");
    assert_eq!(r.texts, vec!["root", "root.a"]);
    assert_eq!(r.indices[0], vec![0]);
    assert_eq!(r.indices[1], vec![1]);
}

#[test]
fn ancestors_texte_alle_praefixe() {
    let paths = vec!["a.b", "a", "a"];
    let r = ancestors(&paths, "a.b.c");
    // texts = ALLE echten Präfixe (auch solche, deren Label "c" nicht im
    // Store geintert ist — der Text existiert trotzdem); Indices nur für
    // im Store existierende Vorfahren.
    assert_eq!(r.texts, vec!["a", "a.b"]);
    // "a" liegt an Position 1 und 2 (Duplikat-Path).
    assert_eq!(r.indices[0], vec![1, 2]);
    // "a.b" existiert ebenfalls (Position 0).
    assert_eq!(r.indices[1], vec![0]);
}

// ---------------------------------------------------------------------------
// 4. depth_sort
// ---------------------------------------------------------------------------

#[test]
fn depth_sort_niveau_dann_lexikografisch() {
    let paths = vec!["b", "a.b.c", "a", "a.b", "a.a", "b.a"];
    let r = depth_sort(&paths);
    assert_eq!(
        r.items,
        vec!["a", "b", "a.a", "a.b", "b.a", "a.b.c"]
    );
    assert_eq!(r.depths, vec![1, 1, 2, 2, 2, 3]);
    // Stabilität: gleicher Pfad gleich sortiert, Reihenfolge nach Eingabe.
    assert_eq!(r.orig_indices, vec![2, 0, 4, 3, 5, 1]);
}

#[test]
fn depth_sort_labelweise_in_gleicher_tiefe() {
    // Innerhalb gleicher Tiefe sortiert ltree labelweise bytewise:
    // "a.b" < "a.x" ('b' < 'x'), stringwise identisch hier.
    let paths = vec!["a.x", "a.b"];
    let r = depth_sort(&paths);
    assert_eq!(r.items, vec!["a.b", "a.x"]);
}

#[test]
fn depth_sort_dot_ist_bytewise_kleiner() {
    // Labelweise heißt: '.' (0x2E) kommt als NÄCHSTES Label-Sortierzeichen
    // nicht vor — ltree vergleicht Label für Label; "ab" vs "a.c" bei
    // gleicher Tiefe: zweite Labels "b" vs "c" => "ab" < "a.c".
    let paths = vec!["a.c", "ab"];
    let r = depth_sort(&paths);
    assert_eq!(r.items, vec!["ab", "a.c"]);
}

#[test]
fn depth_sort_ungueltiger_pfad_tiefe_0() {
    let paths = vec!["a", "a..b", "a.b"];
    let r = depth_sort(&paths);
    assert_eq!(r.depths[0], 0); // ungültig => nlevel 0, ganz vorn
    assert_eq!(r.items[0], "a..b");
}

// ---------------------------------------------------------------------------
// 5. LCA
// ---------------------------------------------------------------------------

#[test]
fn lca_gemeinsamer_praefix() {
    assert_eq!(lca("r.a.b.c", "r.a.x.y"), "r.a");
    assert_eq!(lca("r", "r.a"), "r");
    assert_eq!(lca("r.a", "r.a"), "r.a"); // identische Pfade
    assert_eq!(lca("a.b", "a.c"), "a");
}

#[test]
fn lca_kein_gemeinsames_label() {
    assert_eq!(lca("x.y", "a.b"), "");
    assert_eq!(lca("", "a.b"), "");
    assert_eq!(lca("a.b", ""), "");
}

// ---------------------------------------------------------------------------
// 6. is_descendant
// ---------------------------------------------------------------------------

#[test]
fn is_descendant_sql_semantik() {
    // SQL: path <@ ancestor — der Ancestor selbst zählt als "true".
    assert!(is_descendant("a.b.c", "a"));
    assert!(is_descendant("a.b.c", "a.b.c")); // selbst
    assert!(is_descendant("a.b", "a.b")); // selbst
    assert!(is_descendant("a", "a")); // selbst
    assert!(!is_descendant("a.b", "a.b.c")); // Vorfahre tiefer als path
    assert!(!is_descendant("ab.c", "a")); // Label-Präfix-Falle
    assert!(!is_descendant("a.b", "x"));
    assert!(!is_descendant("a.b", ""));
}

// ---------------------------------------------------------------------------
// 7. Store: children_of / Stats
// ---------------------------------------------------------------------------

#[test]
fn store_children_in_eingabereihenfolge() {
    let paths = vec!["w", "w.a", "w.c", "w.b", "w.a.x"];
    let store = LtreeStore::new(&paths);
    let kinder = store.children_of("w");
    // Registrierungs-Reihenfolge der Child-Nodes (nicht alphabetisch);
    // virtuelle Präfix-Knoten sind gefiltert.
    assert_eq!(
        kinder.iter().map(|(t, _)| t.as_str()).collect::<Vec<_>>(),
        vec!["w.a", "w.c", "w.b"]
    );
    assert_eq!(
        kinder.iter().map(|(_, i)| i.as_slice()).collect::<Vec<_>>(),
        vec![&[1u32][..], &[2u32][..], &[3u32][..]]
    );
    let kinder2 = store.children_of("w.a");
    assert_eq!(kinder2.len(), 1);
    assert_eq!(kinder2[0].0, "w.a.x");
    assert!(store.children_of("gibt.es.nicht").is_empty());
}

#[test]
fn subtree_duplikat_pfade_alle_zeilen() {
    // Duplikat-Path: SQL liefert eine Zeile JE Eingabe-Zeile; die Engine
    // identifiziert Zeilen über die Eingabe-Indices.
    let paths = vec!["w", "w.a", "w.a", "w.a.b"];
    let r = subtree(&paths, "w");
    // w.a doppelt (Indices 1 und 2): beide erscheinen.
    assert_eq!(r.rel_depths, vec![0, 1, 1, 2]);
    let texte: Vec<&str> = r.indices.iter().map(|&i| paths[i as usize]).collect();
    assert_eq!(texte, vec!["w", "w.a", "w.a", "w.a.b"]);
}

#[test]
fn store_stats_und_path_text() {
    let paths = vec!["w", "w.a", "w.a.b"];
    let store = LtreeStore::new(&paths);
    let (n_paths, n_labels, n_groups, n_nodes, n_entries) = store.stats();
    assert_eq!(n_paths, 3);
    assert_eq!(n_labels, 3); // w, a, b
    assert_eq!(n_groups, 3); // Präfix-Gruppen (1, 2, 3 Labels) je Kette uniq
    assert_eq!(n_nodes, 3); // w, w.a, w.a.b (echte; virtuelle: w.a existiert echt)
    assert_eq!(n_entries, 2); // w.a, w.a.b (Child-Entries)
    assert_eq!(store.path_text(0), "w");
    assert_eq!(store.path_text(2), "w.a.b");
}

#[test]
fn stateless_identisch_zu_store() {
    // Stateless-Funktionen bauen intern einen Store — Ergebnis muss dem
    // expliziten Store entsprechen.
    let paths = vec!["r", "r.a", "r.a.b", "r.c"];
    let store = LtreeStore::new(&paths);
    let s1 = store.subtree("r");
    let s2 = subtree(&paths, "r");
    assert_eq!(s1.indices, s2.indices);
    assert_eq!(s1.rel_depths, s2.rel_depths);
}
