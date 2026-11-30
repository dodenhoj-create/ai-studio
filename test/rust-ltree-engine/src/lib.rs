//! Core-Engine: ltree-Hierarchie-Operationen (julyve_ltree).
//!
//! Parst PostgreSQL ltree-Paths ("root.a1.b2.c3") und berechnet
//! Subtree-/Ancestors-/Depth-Sort-/LCA-Operationen in Rust statt SQL.
//!
//! Semantik deckungsgleich zu SQL ltree-Operatoren:
//! - Subtree: `path <@ root` ⇔ `path == root || path.starts_with(root.".")`
//!   (ltree `<@` schließt den Root selbst ein!)
//! - Depth: `nlevel(path)` = Anzahl Labels
//! - LCA: gemeinsamer Label-Präfix (äquivalent zu SQL `lca(a, b)`)
//! - Ancestors: echte Präfixe von `path`, kürzester zuerst
//! - is_descendant: `<@`-Semantik (der Ancestor selbst zählt mit)
//! - depth_sort: (nlevel, ltree-Ordnung) — ltree sortiert labelweise
//!   bytewise, kürzerer Präfix zuerst (exakt `ORDER BY hierarchy_path`)
//!
//! Performance-Design (Benchmarks in bench/benchmark.py):
//! - Store: alle Pfade als Child-Entries unter ihrem **Parent-Group-Key**
//!   (FNV-1a über Label-ID-Präfixe, Länge eingebacken) in CSR-artigen
//!   Arrays; Subtree-Traversal über u32-Node-IDs, ein Hash-Lookup je
//!   Ergebnis-Gruppe — kein String-Hash/-Clone im Hot-Loop.
//! - Node-ID-Tabellen: ECHTE Knoten (Kette == Eingabe-Pfad, eine Zeile
//!   je Eingabe-Index im Ergebnis — inkl. Duplikat-Pfaden, wie SQL) und
//!   VIRTUELLE Präfix-Knoten (nur Traversierungs-Knoten, damit lücken-
//!   hafte DB-Bestände — Zwischen-Präfixe ohne eigenen Knoten — komplett
//!   erreichbar bleiben; SQL `<@` ist mengenbasiert über den Präfix-Baum).

#[cfg(feature = "pyo3")]
mod pyo3_module;

use std::cmp::Ordering;
use std::collections::{HashMap, HashSet};

// ---------------------------------------------------------------------------
// Parser
// ---------------------------------------------------------------------------

/// Parst einen ltree-Pfad in Label-&str-Slices. Validiert die ltree-Label-
/// Syntax: `[A-Za-z0-9_-]+` (PostgreSQL ltree erlaubt alphanumerisch,
/// Unterstrich UND Bindestrich — der echte Bestand enthält Labels wie
/// "aistudio-prod"), max. 255 Bytes je Label.
/// KEINE Ebenen-Obergrenze: DB-Zeilen können tiefer liegen als die
/// Backend-Input-Regel (max. 31 in `_gueltiger_ltree_pfad`, eam.py) —
/// die Engine indexiert den echten Bestand.
/// Leerer/ungültiger String => leerer Vec.
#[inline]
pub fn parse_ltree(path: &str) -> Vec<&str> {
    if path.is_empty() {
        return Vec::new();
    }
    let mut out: Vec<&str> = Vec::with_capacity(8);
    for label in path.split('.') {
        if label.is_empty()
            || label.len() > 255
            || !label
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b == b'_' || b == b'-')
        {
            return Vec::new(); // ungültig => leer
        }
        out.push(label);
    }
    out
}

/// nlevel()-Äquivalent: Anzahl Labels (0 bei ungültigem/leerem Pfad).
#[inline]
pub fn nlevel(path: &str) -> usize {
    parse_ltree(path).len()
}

/// ltree-Ordnung: Labelweise bytewise, kürzerer Präfix zuerst
/// (entspricht `ORDER BY hierarchy_path` bei `[A-Za-z0-9_]`-Labels).
pub fn cmp_ltree(a: &[&str], b: &[&str]) -> Ordering {
    let n = a.len().min(b.len());
    for i in 0..n {
        let o = a[i].cmp(b[i]);
        if o != Ordering::Equal {
            return o;
        }
    }
    a.len().cmp(&b.len())
}

// ---------------------------------------------------------------------------
// Ergebnis-Strukturen
// ---------------------------------------------------------------------------

/// Subtree-Ergebnis: Eingabe-Indices + relative Tiefen.
///
/// Reihenfolge: **Level-Order** (Ebene für Ebene; Kinder je Parent-Group
/// in Eingabe-Reihenfolge, Parents ihrerseits in der Reihenfolge der
/// vorherigen Ebene). Bewusst NICHT die SQL-Lexikografie: strukturell
/// deterministisch, natürliche UI-Baumordnung, keine Sortierkosten im
/// Hot-Loop. Exakte ltree-Ordnung liefert `depth_sort`.
///
/// Duplikat-Pfade in der Eingabe erscheinen als mehrere Ergebnis-Zeilen
/// (Identität = Eingabe-Zeile) — exakt die SQL-Zeilensemantik.
pub struct SubtreeResult {
    /// Index des Knotens in der Eingabe-`paths`-Liste.
    pub indices: Vec<u32>,
    /// Tiefe relativ zur Wurzel (0 = Wurzel selbst) je Index.
    pub rel_depths: Vec<u32>,
}

/// Ancestors-Ergebnis: Vorfahren-Pfade (kürzester zuerst) + deren
/// Position(en) in der Eingabe-Liste (mehrfach bei Duplikat-Pfaden).
pub struct AncestorsResult {
    /// Vorfahren-Pfade als Label-Text, kürzester zuerst.
    pub texts: Vec<String>,
    /// Eingabe-Indices je Vorfahren-Pfad (parallel zu `texts`).
    pub indices: Vec<Vec<u32>>,
}

/// Depth-Sort-Ergebnis: nach (nlevel, ltree-Ordnung) sortiert.
pub struct DepthSortResult {
    /// Sortierte Pfade (Original-Text).
    pub items: Vec<String>,
    /// nlevel je Item (parallel zu `items`).
    pub depths: Vec<u32>,
    /// Ursprünglicher Eingabe-Index je Item (Stabilität bei Duplikaten).
    pub orig_indices: Vec<u32>,
}

// ---------------------------------------------------------------------------
// Store
// ---------------------------------------------------------------------------

/// CSR-artiger Hierarchie-Store: einmal bauen (O(V·L)), Abfragen mit
/// u32-Internas im Hot-Loop; Strings nur am Rand.
pub struct LtreeStore {
    /// Label-Text je Label-ID.
    labels: Vec<String>,
    /// label_text -> Label-ID (Store-Bau + Start-Lookups am Rand).
    label_ids: HashMap<Box<str>, u32>,
    /// Geparste Kette je Eingabe-Pfad (Label-IDs, Eingabe-Reihenfolge).
    chains: Vec<Vec<u32>>,

    /// CSR: Group g = group_child[g_off[g]..g_off[g+1]] (je ein Entry).
    group_offsets: Vec<u32>,
    /// Label-ID des Kindes je Entry.
    group_child: Vec<u32>,
    /// Node-ID je Entry (Index in node_chain/node_input_origs).
    group_orig: Vec<u32>,
    /// Group-Key der EIGENEN (Kind-)Kette je Entry — nächster
    /// Traversal-Schritt ohne erneutes Hashen.
    entry_child_group: Vec<u64>,
    /// Group-Key -> Kandidaten-Group-Indices (meist genau 1; mehrere nur
    /// bei FNV-Kollision — Präfix-Verifikation entscheidet).
    group_lookup: HashMap<u64, Vec<u32>>,
    /// Label-ID-Präfix je Group (Exaktheits-Verifikation im Lookup).
    group_prefix: Vec<Vec<u32>>,
    /// Node-Lookup: Own-Key (voller Ketten-Hash) -> Node-ID.
    node_lookup: HashMap<u64, u32>,
    /// Kette je Node-ID: echte Knoten tragen ihren Eingabe-Pfad,
    /// virtuelle Präfix-Knoten ihre Präfix-Kette.
    node_chain: Vec<Vec<u32>>,
    /// Eingabe-Indices je Node-ID: echte Knoten = alle Vorkommen des
    /// Pfads (Duplikat-Pfade => mehrere Zeilen, wie SQL); virtuelle
    /// Präfix-Knoten = leer.
    node_input_origs: Vec<Vec<u32>>,
}

/// FNV-1a über Label-IDs (little-endian Bytes), Länge eingebacken —
/// "(a.b)" und "x.a.b" als Group-Keys strikt getrennt.
#[inline]
fn hash_labels(labels: &[u32]) -> u64 {
    let mut h: u64 = 0xcbf2_9ce4_8422_2325;
    for &l in labels {
        for b in l.to_le_bytes() {
            h ^= b as u64;
            h = h.wrapping_mul(0x0000_0100_0000_01B3);
        }
    }
    h ^ ((labels.len() as u64) << 56 | 1)
}

impl LtreeStore {
    /// Store aus Pfad-Strings bauen (Python-Einstiegspunkt).
    pub fn new<S: AsRef<str>>(paths: &[S]) -> LtreeStore {
        let mut labels: Vec<String> = Vec::new();
        let mut label_ids: HashMap<Box<str>, u32> = HashMap::new();
        let mut chains: Vec<Vec<u32>> = Vec::with_capacity(paths.len());
        for p in paths {
            let parsed = parse_ltree(p.as_ref());
            let mut chain: Vec<u32> = Vec::with_capacity(parsed.len());
            for l in parsed {
                chain.push(match label_ids.get(l) {
                    Some(&id) => id,
                    None => {
                        let id = labels.len() as u32;
                        labels.push(l.to_string());
                        label_ids.insert(l.into(), id);
                        id
                    }
                });
            }
            chains.push(chain);
        }
        LtreeStore::from_chains(labels, label_ids, chains)
    }

    /// Store aus geinterten Ketten bauen; von `new` gerufen.
    pub fn from_chains(
        labels: Vec<String>,
        label_ids: HashMap<Box<str>, u32>,
        chains: Vec<Vec<u32>>,
    ) -> LtreeStore {
        // --- Node-Registry + Entries -----------------------------------------
        // (parent_key, child_label, node_id, eigener-Group-Key)
        let mut entries: Vec<(u64, u32, u32, u64)> = Vec::new();
        let mut single_roots: HashMap<u32, Vec<u32>> = HashMap::new();
        let mut node_lookup: HashMap<u64, u32> = HashMap::new();
        let mut node_chain: Vec<Vec<u32>> = Vec::new();
        let mut node_input_origs: Vec<Vec<u32>> = Vec::new();
        let mut next_node: u32 = 0;

        // 1) Echte Knoten: je eindeutiger Eingabe-Kette ein Node; der
        //    Knoten sammelt ALLE Eingabe-Indices (Duplikat-Pfade => mehrere
        //    Ergebnis-Zeilen, SQL-Zeilensemantik).
        for (i, chain) in chains.iter().enumerate() {
            if chain.is_empty() {
                continue;
            }
            let own = hash_labels(chain);
            let nid = match node_lookup.get(&own) {
                Some(&id) => id,
                None => {
                    node_lookup.insert(own, next_node);
                    node_chain.push(chain.clone());
                    node_input_origs.push(Vec::new());
                    let id = next_node;
                    next_node += 1;
                    id
                }
            };
            node_input_origs[nid as usize].push(i as u32);
            if chain.len() == 1 {
                single_roots.entry(chain[0]).or_default().push(nid);
            } else {
                let parent_key = hash_labels(&chain[..chain.len() - 1]);
                entries.push((parent_key, chain[chain.len() - 1], nid, own));
            }
        }

        // 2) Virtuelle Präfix-Knoten (Traversal-Knoten, keine Ergebnis-
        //    Zeilen): jede Präfix-Stufe len (1..len-1) einer Kette, die
        //    nicht bereits echten Knoten/virtuellen Knoten ist.
        for chain in chains.iter() {
            for len in 1..chain.len() {
                let own = hash_labels(&chain[..len]);
                if node_lookup.contains_key(&own) {
                    continue;
                }
                node_lookup.insert(own, next_node);
                node_chain.push(chain[..len].to_vec());
                node_input_origs.push(Vec::new());
                let nid = next_node;
                next_node += 1;
                if len >= 2 {
                    let parent_key = hash_labels(&chain[..len - 1]);
                    entries.push((parent_key, chain[len - 1], nid, own));
                }
            }
        }

        // --- Group-Keys deterministisch in Erstberührungsreihenfolge -------
        let mut order: Vec<u64> = Vec::new();
        let mut seen: HashMap<u64, ()> = HashMap::new();
        for chain in &chains {
            for len in 1..=chain.len() {
                let key = hash_labels(&chain[..len]);
                if seen.insert(key, ()).is_none() {
                    order.push(key);
                }
            }
        }
        let mut group_no: HashMap<u64, u32> = HashMap::with_capacity(order.len());
        for (g, &key) in order.iter().enumerate() {
            group_no.insert(key, g as u32);
        }

        // Entries stabil nach (Group-Index der PARENT-Gruppe, Node-ID)
        // sortieren => CSR in einem Durchlauf aufgebaut (O(E+G)) und
        // Kinder je Parent-Group in Registrierungs-Reihenfolge.
        entries.sort_by_key(|&(pkey, _, nid, _)| (group_no[&pkey], nid));

        // --- Group-Präfixe je Key (Lookup-Verifikation) ---------------------
        let mut prefix_of: HashMap<u64, Vec<u32>> = HashMap::with_capacity(order.len());
        for chain in &chains {
            for len in 1..=chain.len() {
                let key = hash_labels(&chain[..len]);
                prefix_of
                    .entry(key)
                    .or_insert_with(|| chain[..len].to_vec());
            }
        }

        // --- Lookup + CSR aufbauen ------------------------------------------
        let mut group_lookup: HashMap<u64, Vec<u32>> = HashMap::with_capacity(order.len());
        let mut group_prefix: Vec<Vec<u32>> = Vec::with_capacity(order.len());
        for (g, &key) in order.iter().enumerate() {
            group_lookup.entry(key).or_default().push(g as u32);
            group_prefix.push(prefix_of.remove(&key).unwrap_or_default());
        }

        let mut group_offsets: Vec<u32> = Vec::with_capacity(order.len() + 1);
        let mut group_child: Vec<u32> = Vec::with_capacity(entries.len());
        let mut group_orig: Vec<u32> = Vec::with_capacity(entries.len());
        let mut entry_child_group: Vec<u64> = Vec::with_capacity(entries.len());
        group_offsets.push(0);
        let mut cur_g: u32 = 0;
        for &(pkey, label, nid, own) in &entries {
            let g = group_no[&pkey];
            while cur_g < g {
                cur_g += 1;
                group_offsets.push(group_child.len() as u32);
            }
            group_child.push(label);
            group_orig.push(nid);
            entry_child_group.push(own);
        }
        while cur_g < order.len() as u32 {
            cur_g += 1;
            group_offsets.push(group_child.len() as u32);
        }

        LtreeStore {
            labels,
            label_ids,
            chains,
            group_offsets,
            group_child,
            group_orig,
            entry_child_group,
            group_lookup,
            group_prefix,
            node_lookup,
            node_chain,
            node_input_origs,
        }
    }

    // -- interne Lookups -----------------------------------------------------

    #[inline]
    fn label_id_of(&self, label: &str) -> Option<u32> {
        self.label_ids.get(label).copied()
    }

    /// CSR-Bereich (lo, hi) einer Group via Key + Präfix-Verifikation.
    /// None wenn die Group (bzw. mit passendem Präfix) nicht existiert.
    fn group_range(&self, key: u64, prefix: &[u32]) -> Option<(usize, usize)> {
        let cands = self.group_lookup.get(&key)?;
        for &gid in cands {
            if self.group_prefix[gid as usize] == prefix {
                let g = gid as usize;
                return Some((
                    self.group_offsets[g] as usize,
                    self.group_offsets[g + 1] as usize,
                ));
            }
        }
        None
    }

    // -- Abfragen ------------------------------------------------------------

    /// Subtree (`path <@ root`-Semantik, Root inklusive) als Level-Order.
    ///
    /// Der Root muss nicht selbst in `paths` enthalten sein — fehlt er,
    /// beginnt das Ergebnis bei den existierenden Kindern (SQL liefert
    /// dann ebenfalls nur die existierenden Zeilen). Ein unbekanntes
    /// Root-Label => leeres Ergebnis (kein `<@`-Treffer möglich).
    /// Mehrfach-Parents (Diamanten): erste Ankunft gewinnt (minimale
    /// relative Tiefe, identisch zur SQL-MENGE — die Zeilen je Pfad
    /// liefert SQL trotzdem alle; hier kommt jede Eingabe-Zeile je
    /// besuchtem echten Knoten genau einmal vor).
    pub fn subtree(&self, root: &str) -> SubtreeResult {
        let mut res = SubtreeResult {
            indices: Vec::new(),
            rel_depths: Vec::new(),
        };
        let rr = parse_ltree(root);
        if rr.is_empty() {
            return res;
        }
        let mut root_ids: Vec<u32> = Vec::with_capacity(rr.len());
        for l in &rr {
            match self.label_id_of(l) {
                Some(id) => root_ids.push(id),
                None => return res,
            }
        }
        let rkey = hash_labels(&root_ids);

        // visited auf NODE-Ebene (echte + virtuelle Knoten haben disjunkte
        // IDs; jede Node wird genau einmal betreten).
        let mut visited: HashSet<u32> = HashSet::new();

        // A) Wurzel-Knoten selbst (falls als Kette im Store).
        if let Some(&nid) = self.node_lookup.get(&rkey) {
            visited.insert(nid);
            for &orig in &self.node_input_origs[nid as usize] {
                res.indices.push(orig);
                res.rel_depths.push(0);
            }
        }

        // B) Level-Order-BFS ab der Root-Group: Front als (Group-Key,
        //    Node-ID des Group-Besitzers|usize::MAX, Tiefe) — die Verifik-
        //    ations-Kette kommt aus node_chain des Besitzer-Nodes.
        let mut front: Vec<(u64, usize, u32)> = vec![(rkey, usize::MAX, 0)];
        let mut qi = 0usize;
        while qi < front.len() {
            let (gkey, owner, d) = front[qi];
            qi += 1;
            let prefix: &[u32] = if owner == usize::MAX {
                &root_ids
            } else {
                &self.node_chain[owner]
            };
            if let Some((lo, hi)) = self.group_range(gkey, prefix) {
                for k in lo..hi {
                    let nid = self.group_orig[k];
                    if !visited.insert(nid) {
                        continue;
                    }
                    for &orig in &self.node_input_origs[nid as usize] {
                        res.indices.push(orig);
                        res.rel_depths.push(d + 1);
                    }
                    front.push((self.entry_child_group[k], nid as usize, d + 1));
                }
            }
        }
        res
    }

    /// Direkte Kinder eines Pfads: (Kind-Pfad-Text, Eingabe-Indices) je
    /// Child-Entry in Registrierungs-Reihenfolge (virtuelle Präfix-Knoten
    /// sind mit leerer Orig-Liste gefiltert).
    pub fn children_of(&self, path: &str) -> Vec<(String, Vec<u32>)> {
        let rr = parse_ltree(path);
        if rr.is_empty() {
            return Vec::new();
        }
        let mut ids: Vec<u32> = Vec::with_capacity(rr.len());
        for l in &rr {
            match self.label_id_of(l) {
                Some(id) => ids.push(id),
                None => return Vec::new(),
            }
        }
        let key = hash_labels(&ids);
        let mut out = Vec::new();
        if let Some((lo, hi)) = self.group_range(key, &ids) {
            for k in lo..hi {
                let nid = self.group_orig[k] as usize;
                if self.node_input_origs[nid].is_empty() {
                    continue; // virtueller Präfix-Knoten
                }
                let text = self.chain_text(&self.node_chain[nid]);
                out.push((text, self.node_input_origs[nid].clone()));
            }
        }
        out
    }

    /// Label-Kette als Pfad-Text.
    fn chain_text(&self, chain: &[u32]) -> String {
        chain
            .iter()
            .map(|&id| self.labels[id as usize].as_str())
            .collect::<Vec<&str>>()
            .join(".")
    }

    /// Vorfahren eines Pfads (kürzester zuerst) + deren Eingabe-Indices.
    /// Beantwortet auch Pfade, die selbst nicht im Store liegen (reine
    /// Präfix-Zerlegung; Indices dann nur für existierende Vorfahren).
    pub fn ancestors_of(&self, path: &str) -> AncestorsResult {
        let rr = parse_ltree(path);
        let mut res = AncestorsResult {
            texts: Vec::new(),
            indices: Vec::new(),
        };
        if rr.len() < 2 {
            return res; // Root-Label hat keine Vorfahren
        }
        // Label-IDs sammeln; sobald ein Label unbekannt ist, können
        // tiefere Vorfahren keinen Store-Treffer mehr haben.
        let mut ids: Vec<u32> = Vec::with_capacity(rr.len());
        let mut alle_bekannt = true;
        for l in &rr {
            match self.label_id_of(l) {
                Some(id) => ids.push(id),
                None => {
                    alle_bekannt = false;
                    break;
                }
            }
        }
        let max_k = if alle_bekannt { rr.len() } else { ids.len() + 1 };
        for k in 1..max_k.min(rr.len()) {
            res.texts.push(rr[..k].join("."));
            let mut hits: Vec<u32> = Vec::new();
            if k == 1 {
                // Level-1-Vorfahren: alle echten 1-Label-Knoten.
                if let Some(&nid) = self.node_lookup.get(&hash_labels(&ids[..1])) {
                    hits.extend_from_slice(&self.node_input_origs[nid as usize]);
                }
            } else {
                let pprefix = &ids[..k - 1];
                let pkey = hash_labels(pprefix);
                if let Some((lo, hi)) = self.group_range(pkey, pprefix) {
                    let last = ids[k - 1];
                    for e in lo..hi {
                        if self.group_child[e] == last {
                            let nid = self.group_orig[e] as usize;
                            hits.extend_from_slice(&self.node_input_origs[nid]);
                        }
                    }
                }
            }
            res.indices.push(hits);
        }
        if !alle_bekannt {
            // Unbekanntes Label ab Tiefe ids.len(): Vorfahren ab da
            // existieren im Store nicht, die Texte fehlen aber noch.
            for k in (ids.len() + 1)..rr.len() {
                res.texts.push(rr[..k].join("."));
                res.indices.push(Vec::new());
            }
        }
        res
    }

    /// Pfad-Text einer Eingabe-Kette (Index in der ursprünglichen Liste).
    pub fn path_text(&self, idx: usize) -> String {
        self.chain_text(&self.chains[idx])
    }

    /// Diagnostik: (Pfad-Anzahl, Label-Anzahl, Group-Anzahl, Node-Anzahl,
    /// Entry-Anzahl).
    pub fn stats(&self) -> (usize, usize, usize, usize, usize) {
        (
            self.chains.len(),
            self.labels.len(),
            self.group_prefix.len(),
            self.node_chain.len(),
            self.group_child.len(),
        )
    }
}

// ---------------------------------------------------------------------------
// Freie Funktionen (stateless; bauen intern einen temporären Store)
// ---------------------------------------------------------------------------

/// Alle Nachkommen inkl. Root selbst (`<@`-Semantik) als Level-Order.
pub fn subtree(paths: &[&str], root: &str) -> SubtreeResult {
    LtreeStore::new(paths).subtree(root)
}

/// Alle echten Präfixe von `node` (kürzester zuerst) + deren Position(en)
/// innerhalb von `paths`.
pub fn ancestors(paths: &[&str], node: &str) -> AncestorsResult {
    LtreeStore::new(paths).ancestors_of(node)
}

/// Nach (nlevel, ltree-Ordnung) sortiert; Duplikate bleiben erhalten
/// (Stabilität über Eingabe-Index).
pub fn depth_sort(paths: &[&str]) -> DepthSortResult {
    let mut rows: Vec<(u32, Vec<&str>, u32, &str)> = Vec::with_capacity(paths.len());
    for (i, &p) in paths.iter().enumerate() {
        let labels = parse_ltree(p);
        let d = labels.len() as u32;
        rows.push((d, labels, i as u32, p));
    }
    rows.sort_by(|a, b| {
        let o = a.0.cmp(&b.0).then_with(|| cmp_ltree(&a.1, &b.1));
        o.then_with(|| a.2.cmp(&b.2))
    });
    DepthSortResult {
        // Original-Pfadtext (Rund-Trip-garantiert; ungültige Pfade behalten
        // ihren Text, auch wenn parse_ltree sie nicht zerlegen kann).
        items: rows.iter().map(|&(_, _, _, p)| p.to_string()).collect(),
        depths: rows.iter().map(|&(d, _, _, _)| d).collect(),
        orig_indices: rows.iter().map(|&(_, _, i, _)| i).collect(),
    }
}

/// Lowest Common Ancestor zweier Pfade (SQL `lca(a, b)`-Äquivalent):
/// gemeinsamer Label-Präfix; leerer String wenn kein gemeinsames Label.
/// Ohne Store (reine String-Präfix-Berechnung, O(min(La, Lb))).
pub fn lca(a: &str, b: &str) -> String {
    let aa = parse_ltree(a);
    let bb = parse_ltree(b);
    if aa.is_empty() || bb.is_empty() {
        return String::new();
    }
    let n = aa.len().min(bb.len());
    let mut i = 0;
    while i < n && aa[i] == bb[i] {
        i += 1;
    }
    if i == 0 {
        String::new()
    } else {
        aa[..i].join(".")
    }
}

/// `path <@ ancestor`-Äquivalent (der Ancestor selbst zählt mit, wie in
/// SQL `<@`).
pub fn is_descendant(path: &str, ancestor: &str) -> bool {
    let p = parse_ltree(path);
    let a = parse_ltree(ancestor);
    if a.is_empty() || p.len() < a.len() {
        return false;
    }
    p[..a.len()] == a[..]
}

pub fn version() -> &'static str {
    env!("CARGO_PKG_VERSION")
}
