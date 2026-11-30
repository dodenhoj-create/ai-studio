//! Unit-Tests für die BFS-Semantik (pure Rust, ohne pyo3-Feature).
//!
//! Deckt die Semantik-Verträge ab, die das Backend erwartet:
//! 1. Lineare Kette: Tiefen 1..n, via-Pfad vollständig.
//! 2. Diamond: Minimal-Tiefe gewinnt (erste Ankunft), via = kürzester Pfad.
//! 3. Zykel: kein Endlos-Loop, Startknoten kommt nicht ins Ergebnis.
//! 4. max_depth: jenseits der Grenze wird nicht besucht (aber Kanten
//!    an der Grenze zählen in edge_count).
//! 5. Isolierter/fehlender Startknoten: leeres Ergebnis.
//! 6. Stateless vs. Store-Modus: identische Ergebnisse.

use julyve_graph::{blast_radius, GraphStore};

fn ids(res: &julyve_graph::BlastRadiusResult) -> Vec<String> {
    res.items.iter().map(|i| i.id.clone()).collect()
}

#[test]
fn lineare_kette() {
    // a -> b -> c -> d, Kanten-Typen zur Via-Prüfung
    let edges = vec![
        ("a".to_string(), "b".to_string()),
        ("b".to_string(), "c".to_string()),
        ("c".to_string(), "d".to_string()),
    ];
    let types = vec!["runs".to_string(), "uses".to_string(), "calls".to_string()];
    let r = blast_radius(edges.clone(), Some(types.clone()), "a", 0);
    assert_eq!(ids(&r), vec!["b", "c", "d"]);
    assert_eq!(r.affected_count, 3);
    assert_eq!(r.items[0].via, vec!["runs"]);
    assert_eq!(r.items[1].via, vec!["runs", "uses"]);
    assert_eq!(r.items[2].via, vec!["runs", "uses", "calls"]);
    assert_eq!(r.by_depth.get("1").unwrap(), &vec!["b".to_string()]);
    assert_eq!(r.by_depth.get("3").unwrap(), &vec!["d".to_string()]);
    assert_eq!(r.max_depth_reached, 3);
    assert_eq!(r.edge_count, 3);
    // Tiefengrenze 2: d bleibt draußen, Kante c->d zählt trotzdem
    let r2 = blast_radius(edges, Some(types), "a", 2);
    assert_eq!(ids(&r2), vec!["b", "c"]);
    assert_eq!(r2.max_depth_reached, 2);
    assert_eq!(r2.edge_count, 3);
}

#[test]
fn diamond_minimale_tiefe_gewinnt() {
    // r -> p, q ; p, q -> z (z über zwei Pfade erreichbar; min Tiefe 2)
    let edges = vec![
        ("r".to_string(), "p".to_string()),
        ("r".to_string(), "q".to_string()),
        ("p".to_string(), "z".to_string()),
        ("q".to_string(), "z".to_string()),
    ];
    let r = blast_radius(edges, None, "r", 0);
    assert_eq!(ids(&r), vec!["p", "q", "z"]);
    assert_eq!(r.items[2].depth, 2); // z genau einmal, auf Tiefe 2
    assert_eq!(r.affected_count, 3);
}

#[test]
fn zykel_bricht_ab_und_start_bleibt_draussen() {
    // a -> b -> c -> a (Zykel zurück zum Start)
    let edges = vec![
        ("a".to_string(), "b".to_string()),
        ("b".to_string(), "c".to_string()),
        ("c".to_string(), "a".to_string()),
    ];
    let r = blast_radius(edges, None, "a", 0);
    assert_eq!(ids(&r), vec!["b", "c"]);
    assert!(!ids(&r).contains(&"a".to_string()));
    // edge_count: a->b, b->c betreten; c->a trifft besuchtes a (zählt als
    // betretene Kante), b->c über zyklische Erreichung nicht erneut
    assert_eq!(r.edge_count, 3);
    assert_eq!(r.max_depth_reached, 2);
}

#[test]
fn isolierter_und_fehlender_start() {
    let edges = vec![("x".to_string(), "y".to_string())];
    let r1 = blast_radius(edges.clone(), None, "unbekannt", 3);
    assert_eq!(r1.affected_count, 0);
    assert_eq!(r1.max_depth_reached, 0);
    assert_eq!(r1.edge_count, 0);
    assert!(r1.by_depth.is_empty());
    let r2 = blast_radius(edges, None, "y", 3); // y hat keine Out-Edges
    assert_eq!(r2.affected_count, 0);
}

#[test]
fn store_modus_identisch_zu_stateless() {
    let mut edges = Vec::new();
    for i in 0..500 {
        edges.push((format!("n{}", i), format!("n{}", i + 1)));
        if i % 7 == 0 && i > 0 {
            // Querverbindungen für Multi-Path-Strukturen
            edges.push((format!("n{}", i), format!("n{}", i - 3)));
        }
    }
    let r_stateless = blast_radius(edges.clone(), None, "n0", 0);
    let store = GraphStore::with_edges(edges, None);
    let r_store = store.blast_radius("n0", 0);
    assert_eq!(ids(&r_stateless), ids(&r_store));
    assert_eq!(r_stateless.affected_count, r_store.affected_count);
    assert_eq!(r_stateless.edge_count, r_store.edge_count);
    // Store-Wiederverwendung: zweite Abfrage gleiche Ergebnisse
    let r_again = store.blast_radius("n0", 0);
    assert_eq!(ids(&r_store), ids(&r_again));
}

#[test]
fn determinismus_sortierung() {
    // Mehrere Kinder je Ebene: Reihenfolge (Tiefe, ID) auch bei unsortierter
    // Kanten-Eingabe.
    let edges = vec![
        ("root".to_string(), "zeta".to_string()),
        ("root".to_string(), "alpha".to_string()),
        ("zeta".to_string(), "mitte".to_string()),
        ("alpha".to_string(), "anfang".to_string()),
    ];
    let r = blast_radius(edges, None, "root", 0);
    assert_eq!(ids(&r), vec!["alpha", "zeta", "anfang", "mitte"]);
    for v in r.by_depth.values() {
        let sorted = {
            let mut c = v.clone();
            c.sort();
            c == *v
        };
        assert!(sorted);
    }
}
