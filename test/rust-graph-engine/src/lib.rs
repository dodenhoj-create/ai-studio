//! Core-Engine: Blast-Radius BFS + gecachter Graph-Store (julyve_graph).
//!
//! Semantik deckungsgleich zur rekursiven CTE in
//! `app/backend/routers/mcp_server.py::tool_eam_calculate_blast_radius`:
//! - Direction downstream (source_id → target_id)
//! - Tiefe = minimale Ebenenzahl vom Start ("DISTINCT auf erste Ebene")
//! - Startknoten selbst gehört NICHT zum Ergebnis
//! - Ergebnissatz/Tiefen identisch zur CTE (Mengenbasis); `via` = Typen
//!   des kürzesten Pfades — Präzisierung gegenüber der Pfad-Enumeration
//!   der CTE (ein Knoten je Zeile statt eine Zeile je Pfad).
//! - max_depth=0 heißt hier "unbegrenzt" (das Backend clamp't auf 1..=6,
//!   bevor gerufen wird — 0 kommt dort nie durch).
//!
//! Performance-Design (Benchmarks in bench/benchmark.py):
//! - CSR (Compressed Sparse Row) statt HashMap-Nachbarschaft: `edges_dst`
//!   u32-Array + `offsets` je Knoten. BFS läuft über u32-Indices — kein
//!   String-Hash/-Lookup/-Clone im Hot-Loop.
//! - Internale Knoten-IDs sind u32; Strings nur am Rand (Store-Bau,
//!   Ergebnis-Ausgabe).
//! - depth_of als u8-Array (255 = unbesucht) statt HashSet<String>.

 #[cfg(feature = "pyo3")]
mod pyo3_module;

use std::collections::HashMap;

/// Eine betroffene Node mit Tiefe + Via-Kanten-Typen (kürzester Pfad).
#[derive(Debug, Clone)]
pub struct BlastItem {
    pub id: String,
    pub depth: usize,
    pub via: Vec<String>,
}

/// Ergebnis einer Blast-Radius-Analyse.
#[derive(Debug, Clone, Default)]
pub struct BlastRadiusResult {
    /// Items, sortiert nach (Tiefe, ID) — deterministisch.
    pub items: Vec<BlastItem>,
    /// Knoten-IDs je Tiefe ("1".."max") — IDs alphabetisch sortiert.
    pub by_depth: HashMap<String, Vec<String>>,
    /// Anzahl betroffener Knoten (== items.len()).
    pub affected_count: usize,
    /// Von der BFS betretene Kanten (inkl. Kanten zu bereits besuchten
    /// Knoten bzw. Knoten jenseits der Tiefengrenze).
    pub edge_count: usize,
    /// Höchste tatsächlich erreichte Tiefe (0 bei isoliertem Knoten).
    pub max_depth_reached: usize,
}

/// CSR-Store: einmal bauen (O(E)), jede Abfrage O(V+E) ohne Hash-Kosten.
pub struct GraphStore {
    /// Ziel-Knoten-Index je Kante, gruppiert nach Quelle (Eingabe-Reihenfolge).
    edges_dst: Vec<u32>,
    /// Offset-Array: Knoten i hat Kanten edges_dst[offsets[i]..offsets[i+1]].
    offsets: Vec<u32>,
    /// Intern-ID -> Knoten-String (Ergebnis-Ausgabe).
    id_of: Vec<String>,
    /// Knoten-String -> Intern-ID (Start-Lookup je Abfrage).
    index_of: HashMap<String, u32>,
    /// Original-Kanten-Index je CSR-Position (für etypes-Zuordnung).
    csr_orig: Vec<u32>,
    /// Quelle-Intern-ID je CSR-Kante (O(1)-Via-Rekonstruktion).
    csr_src: Vec<u32>,
    /// Kanten-Typen in CSR-Reihenfolge (leer = via nicht befüllen).
    etypes: Vec<String>,
    edge_total: usize,
}

impl GraphStore {
    /// CSR-Store bauen (O(E)). `edge_types` muss (falls gesetzt) genauso
    /// lang wie `edges` sein — sonst panic mit klarer Meldung.
    pub fn with_edges(edges: Vec<(String, String)>, edge_types: Option<Vec<String>>) -> GraphStore {
        let n = edges.len();
        let etypes_in: Vec<String> = match edge_types {
            None => Vec::new(),
            Some(t) => {
                if t.len() != n {
                    panic!("edge_types.len() ({}) != edges.len() ({})", t.len(), n);
                }
                t
            }
        };

        // Knoten-Internaufbau: je Vorkommen (Quelle/Ziel) eine u32-ID.
        let mut index_of: HashMap<String, u32> = HashMap::with_capacity(n * 2);
        let mut id_of: Vec<String> = Vec::with_capacity(n * 2);
        let mut src_of: Vec<u32> = Vec::with_capacity(n);
        let mut dst_of: Vec<u32> = Vec::with_capacity(n);
        for (s, t) in edges.into_iter() {
            let si = intern_id(&mut index_of, &mut id_of, s);
            let ti = intern_id(&mut index_of, &mut id_of, t);
            src_of.push(si);
            dst_of.push(ti);
        }

        // CSR: Kanten nach Quelle gruppieren, Eingabe-Reihenfolge stabil.
        let nv = id_of.len();
        let mut counts = vec![0u32; nv + 1];
        for &s in &src_of {
            counts[(s + 1) as usize] += 1;
        }
        let mut offsets = vec![0u32; nv + 1];
        for i in 1..=nv {
            offsets[i] = offsets[i - 1] + counts[i];
        }
        let mut edges_dst = vec![0u32; n];
        let mut csr_orig = vec![0u32; n];
        let mut csr_src = vec![0u32; n];
        let mut cursor = offsets.clone();
        for i in 0..n {
            let s = src_of[i] as usize;
            let pos = cursor[s] as usize;
            edges_dst[pos] = dst_of[i];
            csr_orig[pos] = i as u32;
            csr_src[pos] = s as u32;
            cursor[s] += 1;
        }
        // etypes in CSR-Reihenfolge umsortieren (einmalig, nicht je Abfrage).
        let etypes_csr: Vec<String> = if etypes_in.is_empty() {
            Vec::new()
        } else {
            csr_orig.iter().map(|&o| etypes_in[o as usize].clone()).collect()
        };

        GraphStore {
            edges_dst,
            offsets,
            id_of,
            index_of,
            csr_orig,
            csr_src,
            etypes: etypes_csr,
            edge_total: n,
        }
    }

    /// Downstream-BFS vom Startknoten (O(V+E) je Abfrage; der einzige
    /// String-Lookup ist der Startknoten selbst).
    pub fn blast_radius(&self, start_node: &str, max_depth: usize) -> BlastRadiusResult {
        const UNBESUCHT: u32 = u32::MAX;
        let si = match self.index_of.get(start_node) {
            Some(&i) => i as usize,
            None => return BlastRadiusResult::default(),
        };
        let nv = self.id_of.len();
        let mut depth_of: Vec<u32> = vec![UNBESUCHT; nv];
        let mut parent_edge: Vec<u32> = vec![u32::MAX; nv];
        let mut queue: Vec<u32> = Vec::with_capacity(nv);
        depth_of[si] = 0;
        queue.push(si as u32);
        let mut head = 0usize;
        let mut edge_count: usize = 0usize;
        let mut max_reached: usize = 0usize;

        // ---- BFS über CSR (u32-only) ----
        while head < queue.len() {
            let node = queue[head] as usize;
            head += 1;
            let d = depth_of[node] as usize;
            let lo = self.offsets[node] as usize;
            let hi = self.offsets[node + 1] as usize;
            for ei in lo..hi {
                edge_count += 1;
                let t = self.edges_dst[ei] as usize;
                if depth_of[t] != UNBESUCHT {
                    continue; // Minimal-Tiefe: erste Ankunft gewinnt
                }
                let nd = d + 1;
                if max_depth > 0 && nd > max_depth {
                    continue;
                }
                depth_of[t] = nd as u32;
                parent_edge[t] = ei as u32;
                if nd > max_reached {
                    max_reached = nd;
                }
                queue.push(t as u32);
            }
        }

        // ---- Ergebnis-Aufbau: Items + Via-Ketten ----
        let hat_types = !self.etypes.is_empty();
        let mut items: Vec<BlastItem> = Vec::with_capacity(queue.len().saturating_sub(1));
        let mut by_depth: HashMap<usize, Vec<String>> = HashMap::new();
        for &q in &queue {
            let n = q as usize;
            let d = depth_of[n] as usize;
            if d == 0 {
                continue; // Startknoten nicht im Ergebnis
            }
            let mut via: Vec<String> = Vec::new();
            if hat_types {
                let mut cur = n;
                while cur != si {
                    let ei = parent_edge[cur] as usize;
                    via.push(self.etypes[ei].clone());
                    cur = self.csr_src[ei] as usize;
                }
                via.reverse();
            }
            let id = self.id_of[n].clone();
            by_depth.entry(d).or_default().push(id.clone());
            items.push(BlastItem { id, depth: d, via });
        }

        // Determinismus: Items nach (Tiefe, ID), by_depth-IDs alphabetisch.
        items.sort_by(|a, b| (a.depth, &a.id).cmp(&(b.depth, &b.id)));
        for v in by_depth.values_mut() {
            v.sort();
        }
        let mut bd: HashMap<String, Vec<String>> = HashMap::with_capacity(by_depth.len());
        for (d, ids) in by_depth {
            bd.insert(d.to_string(), ids);
        }
        BlastRadiusResult {
            affected_count: items.len(),
            items,
            by_depth: bd,
            edge_count,
            max_depth_reached: max_reached,
        }
    }

    /// Diagnostik: (Knoten gesamt, Kanten gesamt).
    pub fn stats(&self) -> (usize, usize) {
        (self.id_of.len(), self.edge_total)
    }
}

/// Intern-ID für einen Knoten-String (get-or-insert).
fn intern_id(index_of: &mut HashMap<String, u32>, id_of: &mut Vec<String>, s: String) -> u32 {
    if let Some(&i) = index_of.get(&s) {
        return i;
    }
    let id = id_of.len() as u32;
    index_of.insert(s.clone(), id);
    id_of.push(s);
    id
}

/// Stateless Convenience: Store-Bau + BFS in einem Aufruf.
pub fn blast_radius(
    edges: Vec<(String, String)>,
    edge_types: Option<Vec<String>>,
    start_node: &str,
    max_depth: usize,
) -> BlastRadiusResult {
    GraphStore::with_edges(edges, edge_types).blast_radius(start_node, max_depth)
}

/// Version (Diagnostik im Backend).
pub fn version() -> &'static str {
    env!("CARGO_PKG_VERSION")
}
