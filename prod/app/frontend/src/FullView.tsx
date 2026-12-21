// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * FullView (Sprint 2.1) — Detailansicht eines EAM-Knotens als Slide-Over Drawer.
 *
 * Direct-Manipulation-Neubau (Notion/Airtable/Linear-Stil): KEIN Edit-Modus,
 * KEINE Save-/Abbrechen-Buttons. Alle Felder sind immer direkt editierbar;
 * Änderungen speichern automatisch 800 ms nach der letzten Eingabe
 * (Stammdaten per PATCH /api/eam/nodes/{id}, Ownership per POST
 * /api/eam/ownerships, EU-AI-Act-Felder per PATCH mit komplettem
 * properties-Stand). Feedback: subtiler Indikator oben rechts
 * (gelb "speichert…" → grün "gespeichert" → aus; rot bei Fehler).
 */

import { useEffect, useRef, useState } from 'react'
import { api, type EamNode, type EamNodeDetail, type EamNodeUpdate } from './api'
import AiActEditor, { type SpeicherStatus } from './AiActEditor'
import { PublicVorlagenKopierenButton, pubVorlagenKontext, wechselZuZielWorkspace } from './PublicVorlagen'

/** Lesbares Label für den Quality-Seal-State. */
function sealLabel(state: string): { icon: string; text: string; farbe: string } {
  const map: Record<string, { icon: string; text: string; farbe: string }> = {
    approved: { icon: '✅', text: 'Approved', farbe: '#22c55e' },
    draft: { icon: '📝', text: 'Draft', farbe: '#3b82f6' },
    rejected: { icon: '❌', text: 'Rejected', farbe: '#ef4444' },
    broken: { icon: '🔧', text: 'Broken', farbe: '#f59e0b' },
  }
  return map[state?.toLowerCase()] ?? { icon: '❓', text: state, farbe: '#9aa0a6' }
}

/** Lesbares Label für Layer. */
function layerLabel(layer: string): string {
  const map: Record<string, string> = {
    LAYER_0_INFRA: 'Ebene 0: Infrastruktur',
    LAYER_1_EAM: 'Ebene 1: EAM',
    LAYER_2_EXECUTION: 'Ebene 2: Execution',
  }
  return map[layer] ?? layer
}

/** Lifecycle-Metadaten (Sprint 1.4, §2.2 polymorph) — Farbe + Klasse je Typ. */
function lifecycleMeta(type: string, status: string): { text: string; farbe: string; klasse: string } {
  const klasse = (
    ['RunEnvironment', 'Application', 'ITComponent', 'Interface', 'TechnicalStack', 'Provider', 'DataObject'].includes(type) ? 'A'
      : ['Objective', 'BusinessCapability', 'Process', 'UserGroup'].includes(type) ? 'B'
      : ['ITArchitecture', 'Project'].includes(type) ? 'C'
      : 'D'
  )
  const map: Record<string, { farbe: string; text: string }> = {
    PLAN: { farbe: '#9aa0a6', text: 'Plan' },
    PHASE_IN: { farbe: '#3b82f6', text: 'Phase-In' },
    ACTIVE: { farbe: '#22c55e', text: 'Active' },
    PHASE_OUT: { farbe: '#f59e0b', text: 'Phase-Out' },
    END_OF_LIFE: { farbe: '#ef4444', text: 'End of Life' },
    BOARD_DRAFT: { farbe: '#9aa0a6', text: 'Board Draft' },
    BOARD_PRESENTATION: { farbe: '#3b82f6', text: 'Board Presentation' },
    BOARD_APPROVED: { farbe: '#22c55e', text: 'Board Approved' },
    BOARD_APPROVED_WITH_CONDITIONS: { farbe: '#a3e635', text: 'Approved w/ Conditions' },
    BOARD_REJECTED: { farbe: '#ef4444', text: 'Board Rejected' },
    BOARD_IMPLEMENTED: { farbe: '#06b6d4', text: 'Implemented' },
    BOARD_VERIFIED: { farbe: '#22c55e', text: 'Verified' },
    AI_GENERATING: { farbe: '#8b5cf6', text: 'AI Generating' },
    AI_REFINED: { farbe: '#8b5cf6', text: 'AI Refined' },
    ET_VALIDATED: { farbe: '#3b82f6', text: 'ET Validated' },
    TEST_PASSED: { farbe: '#22c55e', text: 'Test Passed' },
    TEST_FAILED: { farbe: '#ef4444', text: 'Test Failed' },
    DEPLOYED_PRODUCTION: { farbe: '#22c55e', text: 'Deployed Prod' },
  }
  const m = map[status?.toUpperCase()] ?? { farbe: '#9aa0a6', text: status }
  return { ...m, klasse }
}

/** Owner-Säulen eines Knotens — Pillar (API-Enum) + Anzeige-Label für den Drawer. */
function ownerSaeulenVon(node: NonNullable<EamNodeDetail['node']>): { pillar: string; label: string; id: string | null }[] {
  return [
    { pillar: 'BUSINESS_OWNER', label: 'Business Owner', id: node.business_owner_id || null },
    { pillar: 'DATA_OWNER', label: 'Data Owner', id: node.data_owner_id || null },
    { pillar: 'IT_OWNER', label: 'IT Owner', id: node.it_owner_id || null },
    { pillar: 'AI_OWNER', label: 'AI Owner', id: node.ai_owner_id || null },
  ]
}

/** Draft aller Direct-Manipulation-Felder des Drawers (immer editierbar). */
interface VollEntwurf {
  name: string
  beschreibung: string
  businessCriticality: string
  kritisStatus: string
  lxAiUsage: string
  rto: string
  rpo: string
  lxState: string
  status: string
  owners: Record<string, string>
}

/** Draft aus Node ableiten (Seed nach Laden/Reload). */
function entwurfVonNode(node: EamNode): VollEntwurf {
  return {
    name: node.name,
    beschreibung: node.description ?? '',
    businessCriticality: node.business_criticality || '',
    kritisStatus: node.kritis_status || '',
    lxAiUsage: node.lx_ai_usage || '',
    rto: node.rto || '',
    rpo: node.rpo || '',
    lxState: node.lx_state || 'DRAFT',
    status: node.status || '',
    owners: Object.fromEntries(
      ownerSaeulenVon(node).map((s) => [s.pillar, s.id ?? '']),
    ),
  }
}

/** PATCH-Diff: nur Felder, die der Draft gegenüber dem Node ändern.
 *  Leerer Name bewusst NICHT speichern (Fakt-Sheet braucht einen Namen).
 *  Leere Enum/RTO/RPO-Werte werden dagegen bewusst als "leeren" gesendet —
 *  Direct Manipulation erlaubt Zurücksetzen auf "nicht gesetzt". */
function stammdatenPatch(entwurf: VollEntwurf, node: EamNode): EamNodeUpdate {
  const patch: EamNodeUpdate = { rev: node.rev }
  const neuerName = entwurf.name.trim()
  if (neuerName && neuerName !== node.name) patch.name = neuerName
  const neueBeschreibung = entwurf.beschreibung.trim()
  if (neueBeschreibung !== (node.description ?? '')) patch.description = neueBeschreibung
  if (entwurf.businessCriticality !== (node.business_criticality || '')) patch.business_criticality = entwurf.businessCriticality
  if (entwurf.kritisStatus !== (node.kritis_status || '')) patch.kritis_status = entwurf.kritisStatus
  if (entwurf.lxAiUsage !== (node.lx_ai_usage || '')) patch.lx_ai_usage = entwurf.lxAiUsage
  const nRto = entwurf.rto.trim()
  if (nRto !== (node.rto || '')) patch.rto = nRto
  const nRpo = entwurf.rpo.trim()
  if (nRpo !== (node.rpo || '')) patch.rpo = nRpo
  if (entwurf.lxState !== (node.lx_state || 'DRAFT')) patch.lx_state = entwurf.lxState
  if (entwurf.status !== (node.status || '')) patch.status = entwurf.status
  return patch
}

/** Human-readable Edge-Type-Labels. */
const EDGE_LABELS: Record<string, string> = {
  depends_on: 'Abhängig von',
  provides: 'Stellt bereit für',
  used_by: 'Wird genutzt von',
  relProcessToApplication: 'Zugehörig zu Prozess',
  relProcessToITComponent: 'Nutzt IT-Komponente',
  relProcessToUserGroup: 'Wird genutzt von Gruppe',
  relBusinessCapabilityToApplication: 'Supportet Business-Capability',
  relApplicationToITComponent: 'Läuft auf IT-Komponente',
  relApplicationToInterface: 'Nutzt Interface',
  relApplicationToDataObject: 'Verarbeitet Datenobjekt',
  relApplicationToProvider: 'Gehostet bei Provider',
  relApplicationToRunEnvironment: 'Läuft in Umgebung',
  relApplicationToTechnicalStack: 'Basiert auf Tech-Stack',
  consumes: 'Konsumiert',
  produces: 'Produziert',
}

function edgeLabel(edgeType: string): string {
  return EDGE_LABELS[edgeType] ?? edgeType.replace(/_/g, ' ')
}

const FELD_LABEL: React.CSSProperties = {
  fontSize: 11,
  fontWeight: 700,
  color: '#9aa0a6',
  marginBottom: 6,
}

/** Notion-Stil: Inline-Felder sind transparent und bekommen erst bei
 *  Hover/Fokus Fläche und Rahmen — kein Formular-Wrapper, keine Buttons. */
const INLINE_EDIT_CSS = `
  .fv-inline { background: transparent; border: 1px solid transparent; border-radius: 5px; color: #e8eaed; font-family: 'system-ui', sans-serif; transition: background 0.12s ease, border-color 0.12s ease; }
  .fv-inline:hover { background: #23262c; border-color: #3d5175; cursor: pointer; }
  .fv-inline:focus { outline: none; background: #23262c; border-color: #4c8bf5; cursor: text; }
  select.fv-inline { cursor: pointer; }
  .fv-inline::placeholder { color: #565b64; }
`

/** Pillar (API-Enum) → Fast-Path-Spalte am Node (RACI-Trigger pflegt sie). */
const PILLAR_ZU_SPALTE: Record<string, string> = {
  BUSINESS_OWNER: 'business_owner_id',
  DATA_OWNER: 'data_owner_id',
  IT_OWNER: 'it_owner_id',
  AI_OWNER: 'ai_owner_id',
}

export default function FullView({ nodeId, workspaceId, offen, onSchliessen, onBridgeOeffnen, onGeloescht }: {
  nodeId: string | null
  workspaceId: string
  offen: boolean
  onSchliessen: () => void
  /** Sprint 4.1: Split-Screen Bridge Mode öffnen (Top-Down). */
  onBridgeOeffnen?: (eamOid: string) => void
  /** t_2a4387b4: nach erfolgreichem Löschen (Inventory-Reload durch die Eltern-Komponente). */
  onGeloescht?: (nodeId: string) => void
}) {
  const [detail, setDetail] = useState<EamNodeDetail | null>(null)
  const [loading, setLoading] = useState(false)
  const [fehler, setFehler] = useState('')
  const [reloadTick, setReloadTick] = useState(0)
  /** Bestätigungs-Dialog "wirklich löschen?" (t_2a4387b4). */
  const [loeschDialog, setLoeschDialog] = useState(false)
  const [loeschenLaeuft, setLoeschenLaeuft] = useState(false)
  /** Draft aller Inline-Felder (Direct Manipulation) — immer editierbar. */
  const [entwurf, setEntwurf] = useState<VollEntwurf | null>(null)
  // Ownership: UUID→Name-Map + wählbare Optionen. Bei API-Fehler:
  // Fallback auf gekürzte UUID-Anzeige.
  const [ownerNamen, setOwnerNamen] = useState<Record<string, string>>({})
  const [ownerOptionen, setOwnerOptionen] = useState<{ id: string; name: string }[]>([])
  /** Subtiler Speicher-Indikator: idle=aus, laeuft gelb, ok grün (2 s), fehler rot. */
  const [speicherStatus, setSpeicherStatus] = useState<SpeicherStatus>('idle')
  /** Fehlertext für den Tooltip am roten Indikator. */
  const [fehlerText, setFehlerText] = useState('')
  /** Toast-Meldung (FullView lokal, kein App-Kanal nötig). */
  const [toast, setToast] = useState<{ text: string; art: 'ok' | 'info' | 'fehler' } | null>(null)

  /** Refs für Auto-Save-Debounce + Speicher-Queue (keine Stale-Closures). */
  const entwurfRef = useRef<VollEntwurf | null>(null)
  const detailRef = useRef<EamNodeDetail | null>(null)
  /** true, solange es Stammdaten-Eingaben gibt, die der Debounce noch senden muss. */
  const ungespeichertRef = useRef(false)
  const stammdatenTimerRef = useRef<number | null>(null)
  /** 'gespeichert' verschwindet nach 2 s. */
  const okAusbildeTimerRef = useRef<number | null>(null)
  /** Serialisierung aller Auto-Saves (rev-kohärente PATCH-Kette). */
  const sperreRef = useRef<Promise<void>>(Promise.resolve())

  /** Detail-Setzer: hält detailRef SYNCHRON aktuell (Auto-Save-Timer und
   *  Speicher-Queue lesen im Callback den frischen Stand — kein Stale-Closure
   *  für rev-basierte PATCHes). */
  const setzeDetail = (updater: (prev: EamNodeDetail | null) => EamNodeDetail | null) => {
    const next = updater(detailRef.current)
    detailRef.current = next
    setDetail(next)
  }

  const verwerfeStammdatenTimer = () => {
    if (stammdatenTimerRef.current) {
      window.clearTimeout(stammdatenTimerRef.current)
      stammdatenTimerRef.current = null
    }
  }

  const ladeDetail = () => { setReloadTick((t) => t + 1) }

  // t_e6bb502e (v009 §4.2): Public-Vorlagen-Kontext einmalig laden —
  // gehört der geöffnete Knoten zum Tier-'public'-Workspace, zeigt der
  // Header den „In meinen Workspace kopieren"-Button (Deep-Clone dieses
  // Teilbaums + Weiterleitung ins eigene AI Studio).
  const [pubKontext, setPubKontext] = useState<{ publicWsId: string | null; zielWsId: string | null } | null>(null)
  useEffect(() => {
    if (!offen) return
    let aktiv = true
    void pubVorlagenKontext().then((k) => {
      if (aktiv) setPubKontext({ publicWsId: k.publicWsId, zielWsId: k.zielWsId })
    })
    return () => { aktiv = false }
  }, [offen])
  const istPublicKnoten = !!(pubKontext?.publicWsId && workspaceId === pubKontext.publicWsId)

  // Draft-Seeding: wenn neue Detail-Daten ankommen und KEINE Eingaben
  // laufen, wird der Draft aus dem Node befüllt. Laufende Eingaben werden
  // niemals überschrieben (sonst frisst ein Reload zwischenzeitliche
  // Tastenanschläge).
  useEffect(() => {
    if (!detail) return
    if (ungespeichertRef.current) return
    const neu = entwurfVonNode(detail.node)
    entwurfRef.current = neu
    setEntwurf(neu)
  }, [detail])

  /**
   * Detail laden. Drawer zu → pendente Stammdaten-Änderungen werden noch
   * aus dem Ref-Stand persistiert, damit durch das Schließen nichts
   * verloren geht.
   */
  useEffect(() => {
    if (!offen) {
      if (ungespeichertRef.current) void mitSperre(speichereStammdatenKern)
      return
    }
    if (!nodeId) {
      setzeDetail(() => null)
      entwurfRef.current = null
      setEntwurf(null)
      return
    }
    // Node-Wechsel: pendenten Debounce + Indikator verwerfen, Draft neu
    if (detailRef.current?.node.id !== nodeId) {
      verwerfeStammdatenTimer()
      if (okAusbildeTimerRef.current) {
        window.clearTimeout(okAusbildeTimerRef.current)
        okAusbildeTimerRef.current = null
      }
      ungespeichertRef.current = false
      setSpeicherStatus('idle')
      setFehlerText('')
      setzeDetail(() => null)
      entwurfRef.current = null
      setEntwurf(null)
    }
    let aktiv = true
    setLoading(true)
    setFehler('')
    // Detail + Ownership-Metadaten parallel — ein Fehlversuch des
    // Ownership-Abrufs beeinträchtigt den Drawer nicht (Fallback: UUID).
    Promise.all([
      api.eamInventoryNode(nodeId, workspaceId),
      api.eamOwnerships(nodeId, workspaceId).catch(() => null),
    ])
      .then(([d, o]) => {
        if (aktiv) {
          // Rev-Monotonie: Späte Antworten alter reloadTick-GETs dürfen
          // frischere detailRef-Stände (z.B. nach Auto-Saves) nicht
          // überschreiben; bei Node-Wechsel immer übernehmen.
          setzeDetail((prev) => (!prev
            || prev.node.id !== d.node.id
            || d.node.rev >= prev.node.rev ? d : prev))
          setOwnerNamen(o?.owner_names ?? {})
          setOwnerOptionen(o?.owner_options ?? [])
          // Draft-Seeding passiert über den Sync-Effekt (Draft unangetastet,
          // falls inzwischen Eingaben laufen).
        }
      })
      .catch((e) => { if (aktiv) setFehler(e instanceof Error ? e.message : String(e)) })
      .finally(() => { if (aktiv) setLoading(false) })
    return () => { aktiv = false }
  }, [offen, nodeId, workspaceId, reloadTick])

  // Toast nach 4s automatisch ausblenden
  useEffect(() => {
    if (!toast) return
    const t = setTimeout(() => setToast(null), 4000)
    return () => clearTimeout(t)
  }, [toast])

  // ESC schließt den Drawer (wenn der Löschen-Dialog offen ist, schließt ESC
  // stattdessen den Dialog — t_2a4387b4)
  useEffect(() => {
    if (!offen) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      if (loeschDialog) {
        setLoeschDialog(false)
        return
      }
      onSchliessen()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [offen, onSchliessen, loeschDialog])

  // ------------------------------------------------------------------
  // Direct-Manipulation Auto-Save (kein Edit-Modus, keine Buttons)
  // ------------------------------------------------------------------

  /** Start einer Stammdaten-Eingabe: Draft als unspeichert markieren und
   *  Indikator auf neutral zurücksetzen (Der Save-Spin kommt beim Debounce). */
  const markiereEingabeLaufend = () => {
    ungespeichertRef.current = true
    if (okAusbildeTimerRef.current) {
      window.clearTimeout(okAusbildeTimerRef.current)
      okAusbildeTimerRef.current = null
    }
    setSpeicherStatus('idle')
  }

  const setzeEntwurfSofort = (mutator: (v: VollEntwurf) => VollEntwurf) => {
    const vorige = entwurfRef.current
    if (!vorige) return
    const next = mutator(vorige)
    entwurfRef.current = next
    setEntwurf(next)
  }

  /** Alle Auto-Saves serialisiert — rev-basierte PATCHes laufen so in fester
   *  Reihenfolge (409-Wettrennen der parallelen Saves ausgeschlossen). */
  const mitSperre = (fn: () => Promise<void>) => {
    const vorige = sperreRef.current
    const ausfuehrung = vorige.then(fn, fn)
    sperreRef.current = ausfuehrung.catch(() => undefined)
    return ausfuehrung
  }

  /** Subtiler Erfolg: 'gespeichert' 2 s sichtbar, dann aus. */
  const zeigeGespeichert = () => {
    setFehlerText('')
    setSpeicherStatus('ok')
    if (okAusbildeTimerRef.current) window.clearTimeout(okAusbildeTimerRef.current)
    okAusbildeTimerRef.current = window.setTimeout(() => {
      okAusbildeTimerRef.current = null
      setSpeicherStatus((s) => (s === 'ok' ? 'idle' : s))
    }, 2000)
  }

  const zeigeFehler = (text: string) => {
    setFehlerText(text)
    setSpeicherStatus('fehler')
  }

  /** Stammdaten-Auto-Save (Kern): Nur geänderte Felder per PATCH senden.
   *  Bei Rev-Konflikt: frischen Stand laden und genau EINMAL wiederholen. */
  const speichereStammdatenKern = async () => {
    const node = detailRef.current?.node
    const stand = entwurfRef.current
    if (!node || !stand) return
    const patch = stammdatenPatch(stand, node)
    if (Object.keys(patch).length === 1) {
      // Benutzende haben auf den Ausgangswert zurückgetippt — nichts senden.
      if (entwurfRef.current === stand) ungespeichertRef.current = false
      return
    }
    setSpeicherStatus('laeuft')
    try {
      const aktualisiert = await api.eamNodeUpdate(node.id, workspaceId, patch)
      setzeDetail((prev) => (prev ? { ...prev, node: { ...prev.node, ...aktualisiert } } : prev))
      zeigeGespeichert()
      if (entwurfRef.current === stand) ungespeichertRef.current = false
      // Revisions/Edges leise auffrischen (laufen nicht in den Draft-Seeder
      // ein, solange ungespeichertRef true ist). Rev-Monotonie: ältere
      // Antworten (parallel gestartete GETs) dürfen detailRef NICHT
      // zurückdrehen — sonst verwirft der nächste UI-Diff echte Eingaben.
      void api.eamInventoryNode(node.id, workspaceId)
        .then((frisch) => {
          setzeDetail((prev) => (prev
            && frisch.node.id === prev.node.id
            && frisch.node.rev >= prev.node.rev ? frisch : prev))
        })
        .catch(() => undefined)
    } catch (e) {
      const text = e instanceof Error ? e.message : String(e)
      try {
        if (!text.includes('rev=')) throw e
        const frisch = await api.eamInventoryNode(node.id, workspaceId)
        setzeDetail((prev) => (!prev
          || prev.node.id !== frisch.node.id
          || frisch.node.rev >= prev.node.rev ? frisch : prev))
        const stand2 = entwurfRef.current ?? stand
        const erneut = stammdatenPatch(stand2, detailRef.current?.node ?? frisch.node)
        if (Object.keys(erneut).length > 1) {
          const nochmal = await api.eamNodeUpdate(frisch.node.id, workspaceId, erneut)
          setzeDetail((prev) => (prev ? { ...prev, node: { ...prev.node, ...nochmal } } : prev))
        }
        zeigeGespeichert()
        if (entwurfRef.current === stand2) ungespeichertRef.current = false
      } catch (e2) {
        zeigeFehler(e2 instanceof Error ? e2.message : String(e2))
      }
    }
  }

  /** Ownership-Auto-Save (Kern): diskreter Commit, keine Debounce nötig. */
  const speichereOwnerKern = async (pillar: string, wert: string) => {
    const node = detailRef.current?.node
    if (!node || !wert) return
    setSpeicherStatus('laeuft')
    try {
      await api.eamOwnerSetzen(workspaceId, node.id, pillar, wert)
      // Fast-Path-Spalte lokal aktualisieren (Rest übernimmt der leise Reload)
      const spalte = PILLAR_ZU_SPALTE[pillar]
      setzeDetail((prev) => (prev && spalte
        ? { ...prev, node: { ...prev.node, [spalte]: wert } }
        : prev))
      zeigeGespeichert()
      void api.eamInventoryNode(node.id, workspaceId)
        .then((frisch) => {
          setzeDetail((prev) => (prev
            && frisch.node.id === prev.node.id
            && frisch.node.rev >= prev.node.rev ? frisch : prev))
        })
        .catch(() => undefined)
    } catch (e) {
      zeigeFehler(e instanceof Error ? e.message : String(e))
    }
  }

  /** AI-Act-Auto-Saves aus AiActEditor bedienen denselben Indikator. */
  const uebernehmeStatusVonAiAct = (s: SpeicherStatus) => {
    if (s === 'ok') zeigeGespeichert()
    else if (s === 'fehler') zeigeFehler('Fehler beim Speichern der AI-Act-Felder')
    else setSpeicherStatus(s)
  }

  /** 800 ms nach der letzten Stammdaten-Eingabe speichern (Debounce). */
  const planeStammdatenSpeichern = () => {
    verwerfeStammdatenTimer()
    stammdatenTimerRef.current = window.setTimeout(() => {
      stammdatenTimerRef.current = null
      void mitSperre(speichereStammdatenKern)
    }, 800)
  }

  /** Inline-Feld geändert → Draft aktualisieren + debounced Auto-Save planen. */
  const setzeFeld = (feld: keyof Omit<VollEntwurf, 'owners'>, wert: string) => {
    setzeEntwurfSofort((v) => ({ ...v, [feld]: wert }))
    markiereEingabeLaufend()
    planeStammdatenSpeichern()
  }

  /** Owner-Dropdown geändert → sofort speichern (diskreter Commit). */
  const setzeOwner = (pillar: string, wert: string) => {
    setzeEntwurfSofort((v) => ({ ...v, owners: { ...v.owners, [pillar]: wert } }))
    // Abwahl (Leer-Option) bleibt bewusst außen vor — nichts senden.
    if (!wert) return
    markiereEingabeLaufend()
    void mitSperre(() => speichereOwnerKern(pillar, wert))
  }

  // Unmount: laufende Debounce-Timer verwerfen.
  useEffect(() => () => {
    verwerfeStammdatenTimer()
    if (okAusbildeTimerRef.current) {
      window.clearTimeout(okAusbildeTimerRef.current)
      okAusbildeTimerRef.current = null
    }
  }, [])

  if (!offen) return null

  const node = detail?.node
  const seal = node ? sealLabel(node.lx_state) : null
  const completion = node ? Math.round(node.completion_score * 100) : null

  /** Farben des Subtil-Indikators je Speicherstatus. */
  const indikatorFarben = speicherStatus === 'laeuft'
    ? { farbe: '#fbbf24', grund: 'rgba(251,191,36,0.12)', rahmen: '#f59e0b' }
    : speicherStatus === 'ok'
      ? { farbe: '#22c55e', grund: 'rgba(34,197,94,0.12)', rahmen: '#22c55e' }
      : { farbe: '#ef4444', grund: 'rgba(239,68,68,0.12)', rahmen: '#ef4444' }

  return (
    <>
      {/* Backdrop */}
      <div
        data-testid="fullview-backdrop"
        onClick={onSchliessen}
        style={{
          position: 'fixed',
          inset: 0,
          background: 'rgba(0,0,0,0.4)',
          zIndex: 1000,
          transition: 'opacity 0.2s',
        }}
      />
      {/* Toast (Speichern/Validierung, t_b61098f8) */}
      {toast && (
        <div
          data-testid="fullview-toast"
          style={{
            position: 'fixed', bottom: 18, right: 18, zIndex: 1002,
            maxWidth: 420, padding: '10px 14px', borderRadius: 8,
            fontSize: 12, color: '#fff',
            background: toast.art === 'fehler' ? '#7f1d1d'
              : toast.art === 'ok' ? '#14532d' : '#1e3a5f',
            border: `1px solid ${toast.art === 'fehler' ? '#ef4444'
              : toast.art === 'ok' ? '#22c55e' : '#4c8bf5'}`,
            boxShadow: '0 4px 16px rgba(0,0,0,0.5)',
          }}
        >
          {toast.text}
        </div>
      )}

      {/* t_2a4387b4: Bestätigungs-Dialog "wirklich löschen?" — Overlay über
          dem Drawer (zIndex 1003), bewusst KEIN window.confirm (Testbarkeit +
          konsistentes Dark-Theme). */}
      {loeschDialog && node && (
        <div
          data-testid="fullview-delete-dialog"
          style={{
            position: 'fixed', inset: 0, zIndex: 1003,
            background: 'rgba(0,0,0,0.5)',
            display: 'flex', alignItems: 'center', justifyContent: 'center',
          }}
          onClick={() => { if (!loeschenLaeuft) setLoeschDialog(false) }}
        >
          <div
            style={{
              background: '#1e2128', border: '1px solid #ef4444',
              borderRadius: 10, padding: '20px 22px', maxWidth: 360, width: '90%',
              boxShadow: '0 8px 32px rgba(0,0,0,0.6)',
              fontFamily: 'system-ui, sans-serif',
            }}
            onClick={(e) => e.stopPropagation()}
          >
            <div style={{ fontSize: 15, fontWeight: 700, color: '#e8eaed', marginBottom: 8 }}>
              Objekt „{node.name}" wirklich löschen?
            </div>
            <div style={{ fontSize: 12, color: '#9aa0a6', lineHeight: 1.5, marginBottom: 16 }}>
              Das Objekt wird entfernt (Soft-Delete) und verschwindet aus dem
              Inventory. Beziehungen zu anderen Objekten werden mitgelöscht.
            </div>
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
              <button
                type="button"
                data-testid="fullview-delete-cancel"
                disabled={loeschenLaeuft}
                onClick={() => setLoeschDialog(false)}
                style={{
                  fontSize: 12, padding: '6px 14px', cursor: 'pointer',
                  color: '#e8eaed', background: '#23262c',
                  border: '1px solid #3d5175', borderRadius: 6,
                  fontFamily: 'system-ui, sans-serif',
                }}
              >
                Abbrechen
              </button>
              <button
                type="button"
                data-testid="fullview-delete-confirm"
                disabled={loeschenLaeuft}
                onClick={async () => {
                  setLoeschenLaeuft(true)
                  try {
                    await api.eamNodeLoeschen(node.id, workspaceId)
                    setLoeschDialog(false)
                    setToast({ text: `Objekt „${node.name}" gelöscht`, art: 'ok' })
                    onGeloescht?.(node.id)
                    // Drawer nach kurzer Toast-Sichtbarkeit schließen.
                    setTimeout(() => onSchliessen(), 1200)
                  } catch (e) {
                    setLoeschDialog(false)
                    setToast({
                      text: e instanceof Error ? e.message : String(e),
                      art: 'fehler',
                    })
                  } finally {
                    setLoeschenLaeuft(false)
                  }
                }}
                style={{
                  fontSize: 12, padding: '6px 14px', cursor: loeschenLaeuft ? 'wait' : 'pointer',
                  color: '#fff', background: '#b91c1c',
                  border: '1px solid #ef4444', borderRadius: 6, fontWeight: 700,
                  fontFamily: 'system-ui, sans-serif',
                  opacity: loeschenLaeuft ? 0.6 : 1,
                }}
              >
                {loeschenLaeuft ? 'Lösche…' : 'Löschen'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Drawer */}
      <div
        data-testid="fullview-drawer"
        style={{
          position: 'fixed',
          top: 0,
          right: 0,
          width: 480,
          maxWidth: '90vw',
          height: '100vh',
          background: '#1e2128',
          borderLeft: '1px solid #2a2e35',
          zIndex: 1001,
          display: 'flex',
          flexDirection: 'column',
          fontFamily: 'system-ui, sans-serif',
          boxShadow: '-4px 0 24px rgba(0,0,0,0.4)',
        }}
      >
        {/* Direct-Manipulation: Inline-Felder transparent, erst Hover/Fokus
            zeigt Fläche und Rahmen (kein Formular-Wrapper, keine Buttons). */}
        <style>{INLINE_EDIT_CSS}</style>

        {/* Header (Neubau): Name als Input direkt editierbar, Typ-/Seal-Badges,
            Completion-Ring + subtiler Auto-Save-Indikator oben rechts. */}
        <div
          style={{
            padding: '14px 20px',
            borderBottom: '1px solid #2a2e35',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <button
              type="button"
              data-testid="fullview-close"
              onClick={onSchliessen}
              style={{
                background: 'transparent',
                border: 'none',
                color: '#9aa0a6',
                fontSize: 18,
                cursor: 'pointer',
                padding: '2px 6px',
                flexShrink: 0,
              }}
            >
              ✕
            </button>
            {/* Name: <input> IST IMMER editierbar — kein Edit-Modus mehr. */}
            {node && entwurf ? (
              <input
                data-testid="fullview-edit-name"
                value={entwurf.name}
                onChange={(e) => setzeFeld('name', e.target.value)}
                title="Name — speichert automatisch 800 ms nach der letzten Eingabe"
                className="fv-inline"
                style={{
                  fontSize: 15,
                  fontWeight: 700,
                  flex: '1 1 140px',
                  minWidth: 120,
                  padding: '4px 8px',
                }}
              />
            ) : (
              <span style={{ fontSize: 15, fontWeight: 700, color: '#e8eaed', flex: '1 1 auto' }}>
                {loading ? 'Lade…' : '—'}
              </span>
            )}
            {node && (
              <span
                style={{
                  fontSize: 10,
                  color: '#9aa0a6',
                  border: '1px solid #3d5175',
                  borderRadius: 4,
                  padding: '1px 6px',
                  flexShrink: 0,
                }}
              >
                {node.node_type}
              </span>
            )}
            {node && seal && (
              <span
                title={`Quality Seal: ${seal.text}`}
                style={{
                  fontSize: 11,
                  color: seal.farbe,
                  background: `${seal.farbe}18`,
                  border: `1px solid ${seal.farbe}`,
                  borderRadius: 4,
                  padding: '2px 8px',
                  flexShrink: 0,
                }}
              >
                {seal.icon} {seal.text}
              </span>
            )}
            {/* t_e6bb502e (v009 §4.2): Per-Knoten-Clone-Button im Public
                Workspace — kopiert den Teilbaum dieses Knotens in den
                eigenen Workspace und leitet dorthin weiter. */}
            {node && istPublicKnoten && (
              <PublicVorlagenKopierenButton
                nodeId={node.id}
                zielWsId={pubKontext?.zielWsId ?? null}
                onKopiert={(r) => {
                  // Konzept §4.2 Schritt 3: Weiterleitung ins eigene ⚡ AI
                  // Studio — Drawer zu, Workspace wechseln, Kopie öffnen.
                  onSchliessen()
                  if (r.ziel_wurzel_id) {
                    setTimeout(() => wechselZuZielWorkspace(
                      String(pubKontext?.zielWsId), r.ziel_wurzel_id), 150)
                  }
                }}
              />
            )}
            {/* Completion-Ring (Header): Fortschritt kompakt visuell. */}
            {node && completion !== null && (
              <span
                data-testid="fullview-completion-ring"
                title={`${completion}% vollständig`}
                style={{ position: 'relative', width: 26, height: 26, flexShrink: 0 }}
              >
                <svg width="26" height="26" viewBox="0 0 26 26">
                  <circle cx="13" cy="13" r="10" fill="none" stroke="#2f343c" strokeWidth="3" />
                  <circle
                    cx="13"
                    cy="13"
                    r="10"
                    fill="none"
                    stroke="#4c8bf5"
                    strokeWidth="3"
                    strokeDasharray={`${(completion * 62.83) / 100} 62.83`}
                    strokeLinecap="round"
                    transform="rotate(-90 13 13)"
                  />
                </svg>
                <span
                  style={{
                    position: 'absolute',
                    inset: 0,
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    fontSize: 7,
                    color: '#9aa0a6',
                  }}
                >
                  {completion}
                </span>
              </span>
            )}
            {/* Subtiler Auto-Save-Indikator: gelb → grün (2 s) → aus;
                rot bleibt stehen, bis die nächste Eingabe ihn löst. */}
            {speicherStatus !== 'idle' && (
              <span
                data-testid="fullview-save-indicator"
                title={speicherStatus === 'fehler' ? (fehlerText || 'Fehler beim Speichern') : undefined}
                style={{
                  marginLeft: 'auto',
                  flexShrink: 0,
                  fontSize: 10,
                  fontWeight: 700,
                  borderRadius: 4,
                  padding: '2px 8px',
                  whiteSpace: 'nowrap',
                  color: indikatorFarben.farbe,
                  background: indikatorFarben.grund,
                  border: `1px solid ${indikatorFarben.rahmen}`,
                }}
              >
                {speicherStatus === 'laeuft' ? '⏳ speichert…'
                  : speicherStatus === 'ok' ? '✓ gespeichert'
                  : '⚠ Fehler beim Speichern'}
              </span>
            )}
          </div>
          {/* Aktions-Knopf-Reihe — Navigation/destruktiv bewusst sichtbar,
              aber KEINE Speichern-/Abbrechen-Buttons mehr. */}
          {node && (
            <div
              style={{
                display: 'flex',
                justifyContent: 'flex-end',
                gap: 6,
                marginTop: 8,
                flexWrap: 'wrap',
              }}
            >
          {/* Dogfood F9: Link/Browse-Button zur Full-View-Page (#/inventory/<type>/<id>)
              — aus dem Inventory-Drawer ist die Vollansicht mit allen 10 Sektionen
              direkt erreichbar (schliesst den Drawer und wechselt die Route). */}
          {node && (
            <button
              type="button"
              data-testid="fullview-open-page-btn"
              onClick={() => {
                onSchliessen()
                window.location.hash = `#/inventory/${encodeURIComponent(node.node_type)}/${node.id}`
              }}
              title="Vollansicht öffnen (Full View Page mit allen 10 Sektionen)"
              style={{
                fontSize: 10,
                color: '#4c8bf5',
                fontWeight: 700,
                background: 'transparent',
                border: '1px solid #3d5175',
                borderRadius: 6,
                padding: '4px 8px',
                cursor: 'pointer',
                fontFamily: 'system-ui, sans-serif',
                whiteSpace: 'nowrap',
              }}
            >
              ⛶ Vollansicht öffnen
            </button>
          )}
          {/* t_2a4387b4: Löschen-Button (Soft-Delete, RBAC Admin/Owner —
              Backend lehnt 403 ab; Button hier bewusst immer sichtbar, damit
              Owner-Nicht-Admins die Aktion ebenfalls erreichen). */}
          {node && (
            <button
              type="button"
              data-testid="fullview-delete-btn"
              onClick={() => setLoeschDialog(true)}
              title="Objekt löschen (Soft-Delete, kann via Admin wiederhergestellt werden)"
              style={{
                fontSize: 10,
                color: '#f87171',
                fontWeight: 700,
                background: 'rgba(239,68,68,.12)',
                border: '1px solid #ef4444',
                borderRadius: 6,
                padding: '4px 8px',
                cursor: 'pointer',
                fontFamily: 'system-ui, sans-serif',
                whiteSpace: 'nowrap',
              }}
            >
              🗑 Löschen
            </button>
          )}
          {/* Sprint 4.1: Top-Down für Application/ITArchitecture auf Ebene 1.
              v005-rev2: Der Button initialisiert per 🚀 ein KI-Studio-Projekt
              (bridge/initialize-project) und öffnet danach die Bridge-View. */}
          {node && ['Application', 'ITArchitecture', 'application', 'it_architecture'].includes(node.node_type)
            && onBridgeOeffnen && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
              <button
                type="button"
                data-testid="open-in-ki-studio-btn"
                onClick={async () => {
                  // v005-TopDown: erst Projekt initialisieren (erzeugt die
                  // idee mit vererbten Attributen), dann Bridge öffnen.
                  // Bereits verknüpfte Application: kein zweites Projekt —
                  // initialize liefert 409 nur bei anderem Knoten; hier
                  // tolerieren wir beide Fälle und öffnen die Bridge.
                  try {
                    await api.bridgeInitialize({
                      workspace_id: workspaceId, node_id: node.id,
                    })
                  } catch (e) {
                    console.warn('bridge initialize:', e)
                  }
                  // Hash erst NACH dem Initialize setzen, damit zurBridgeOeffnen
                  // den frischen linked_idee_oid aus dem Inventory liest.
                  onBridgeOeffnen(node.id)
                }}
                title="KI-Studio-Projekt aus dieser Application initialisieren + Split-Screen Bridge öffnen"
                style={{
                  fontSize: 10,
                  color: '#4c8bf5',
                  fontWeight: 700,
                  background: 'rgba(76,139,245,.15)',
                  border: '1px solid #4c8bf5',
                  borderRadius: 6,
                  padding: '4px 8px',
                  cursor: 'pointer',
                  fontFamily: 'system-ui, sans-serif',
                  whiteSpace: 'nowrap',
                }}
              >
                🚀 In Julyve AI Studio öffnen
              </button>
            </div>
          )}
          </div>
          )}
        </div>

        {/* Body (scrollable — edit form is INSIDE body so it scrolls with content) */}
        <div style={{ flex: 1, overflowY: 'auto', padding: '0' }}>
          {loading && (
            <div style={{ color: '#9aa0a6', fontSize: 13, padding: '16px 20px' }}>Lade Details…</div>
          )}
          {fehler && (
            <div style={{ color: '#f87171', fontSize: 13, marginBottom: 12, padding: '16px 20px' }}>{fehler}</div>
          )}

          {/* Direct-Manipulation-Body: Formular-Wrapper entfallen — die
              Inline-Felder (Beschreibung, Stammdaten, Ownership) sind
              direkt unten im Detail-Container. */}


          {node && entwurf && (
            <div style={{ padding: '16px 20px' }}>
              {/* Meta-Badges (Seal/Completion/Ring bewusst im Header). */}
              <div
                style={{
                  display: 'flex',
                  gap: 8,
                  flexWrap: 'wrap',
                  marginBottom: 16,
                }}
              >
                <span
                  style={{
                    fontSize: 11,
                    color: '#4c8bf5',
                    background: 'rgba(76,139,245,0.12)',
                    border: '1px solid #4c8bf5',
                    borderRadius: 4,
                    padding: '2px 8px',
                  }}
                >
                  {layerLabel(node.layer)}
                </span>
                <span
                  style={{
                    fontSize: 11,
                    color: lifecycleMeta(node.node_type, node.status).farbe,
                    background: 'rgba(154,160,166,0.12)',
                    border: '1px solid ' + lifecycleMeta(node.node_type, node.status).farbe,
                    borderRadius: 4,
                    padding: '2px 8px',
                  }}
                >
                  {lifecycleMeta(node.node_type, node.status).klasse}·{lifecycleMeta(node.node_type, node.status).text}
                </span>
              </div>

              {/* Beschreibung — <textarea> IMMER editierbar, direkt im Body. */}
              <div style={{ marginBottom: 18 }}>
                <div style={FELD_LABEL}>Beschreibung</div>
                <textarea
                  data-testid="fullview-edit-beschreibung"
                  rows={4}
                  value={entwurf.beschreibung}
                  onChange={(e) => setzeFeld('beschreibung', e.target.value)}
                  placeholder="Beschreibung hinzufügen…"
                  title="Beschreibung — speichert automatisch 800 ms nach der letzten Eingabe"
                  className="fv-inline"
                  style={{
                    width: '100%',
                    fontSize: 13,
                    lineHeight: 1.5,
                    padding: '6px 8px',
                    resize: 'vertical',
                    boxSizing: 'border-box',
                    display: 'block',
                  }}
                />
              </div>

              {/* Stammdaten-Felder als Inline-Edit-Zeilen (immer editierbar,
                  kei Formular-Wrapper: ändern → 800 ms → Auto-Save). */}
              <div
                style={{
                  display: 'grid',
                  gridTemplateColumns: '1fr 1fr',
                  gap: '10px 12px',
                  marginBottom: 18,
                }}
              >
                <div>
                  <div style={FELD_LABEL}>Business Criticality</div>
                  <select
                    data-testid="fullview-edit-criticality"
                    value={entwurf.businessCriticality}
                    onChange={(e) => setzeFeld('businessCriticality', e.target.value)}
                    className="fv-inline"
                    style={{ width: '100%', fontSize: 12, padding: '5px 8px' }}
                  >
                    <option value="">— nicht gesetzt —</option>
                    <option value="businessCritical">🔴 Business Critical</option>
                    <option value="businessOperational">🟠 Business Operational</option>
                    <option value="businessSupportive">🟡 Business Supportive</option>
                    <option value="businessAdministrative">⚪ Business Administrative</option>
                  </select>
                </div>
                <div>
                  <div style={FELD_LABEL}>KRITIS Relevanz</div>
                  <select
                    data-testid="fullview-edit-kritis"
                    value={entwurf.kritisStatus}
                    onChange={(e) => setzeFeld('kritisStatus', e.target.value)}
                    className="fv-inline"
                    style={{ width: '100%', fontSize: 12, padding: '5px 8px' }}
                  >
                    <option value="">— nicht gesetzt —</option>
                    <option value="notInKritisScope">✅ Not in KRITIS Scope</option>
                    <option value="critical">🔴 Critical</option>
                    <option value="high">🟠 High</option>
                    <option value="moderate">🟡 Moderate</option>
                    <option value="low">🟢 Low</option>
                  </select>
                </div>
                <div>
                  <div style={FELD_LABEL}>AI Usage</div>
                  <select
                    data-testid="fullview-edit-ai-usage"
                    value={entwurf.lxAiUsage}
                    onChange={(e) => setzeFeld('lxAiUsage', e.target.value)}
                    className="fv-inline"
                    style={{ width: '100%', fontSize: 12, padding: '5px 8px' }}
                  >
                    <option value="">— nicht gesetzt —</option>
                    <option value="none">Keine AI</option>
                    <option value="aiEnabled">AI Enabled</option>
                    <option value="inference">Inference</option>
                    <option value="training">Training</option>
                    <option value="fine-tuning">Fine-Tuning</option>
                    <option value="hosting">Hosting</option>
                  </select>
                </div>
                <div>
                  <div style={FELD_LABEL}>RTO / RPO</div>
                  <div style={{ display: 'flex', gap: 8 }}>
                    <input
                      data-testid="fullview-edit-rto"
                      value={entwurf.rto}
                      onChange={(e) => setzeFeld('rto', e.target.value)}
                      placeholder="z.B. 4h"
                      title="RTO (Recovery Time) — speichert automatisch"
                      className="fv-inline"
                      style={{ width: '100%', fontSize: 12, padding: '5px 8px' }}
                    />
                    <input
                      data-testid="fullview-edit-rpo"
                      value={entwurf.rpo}
                      onChange={(e) => setzeFeld('rpo', e.target.value)}
                      placeholder="z.B. 1h"
                      title="RPO (Recovery Point) — speichert automatisch"
                      className="fv-inline"
                      style={{ width: '100%', fontSize: 12, padding: '5px 8px' }}
                    />
                  </div>
                </div>
                <div>
                  <div style={FELD_LABEL}>Quality Seal (Lifecycle)</div>
                  <select
                    data-testid="fullview-edit-lx_state"
                    value={entwurf.lxState}
                    onChange={(e) => setzeFeld('lxState', e.target.value)}
                    title="Quality Seal — speichert automatisch"
                    className="fv-inline"
                    style={{ width: '100%', fontSize: 12, padding: '5px 8px' }}
                  >
                    <option value="DRAFT">📝 Draft</option>
                    <option value="APPROVED">✅ Approved</option>
                    <option value="BROKEN">🔧 Broken</option>
                    <option value="REJECTED">❌ Rejected</option>
                  </select>
                </div>
                <div>
                  <div style={FELD_LABEL}>Lifecycle Phase (Status)</div>
                  <select
                    data-testid="fullview-edit-status"
                    value={entwurf.status}
                    onChange={(e) => setzeFeld('status', e.target.value)}
                    title="Lifecycle Phase — speichert automatisch"
                    className="fv-inline"
                    style={{ width: '100%', fontSize: 12, padding: '5px 8px' }}
                  >
                    <option value="PLAN">📋 Plan</option>
                    <option value="PHASE_IN">🔵 Phase-In</option>
                    <option value="ACTIVE">🟢 Active</option>
                    <option value="PHASE_OUT">🟠 Phase-Out</option>
                    <option value="END_OF_LIFE">🔴 End of Life</option>
                    <option value="BOARD_DRAFT">📋 Board Draft</option>
                    <option value="BOARD_PRESENTATION">🔵 Board Presentation</option>
                    <option value="BOARD_APPROVED">🟢 Board Approved</option>
                    <option value="BOARD_APPROVED_WITH_CONDITIONS">🟡 Approved w/ Conditions</option>
                    <option value="BOARD_REJECTED">🔴 Board Rejected</option>
                    <option value="BOARD_IMPLEMENTED">🟢 Implemented</option>
                    <option value="BOARD_VERIFIED">✅ Verified</option>
                    <option value="AI_GENERATING">🤖 AI Generating</option>
                    <option value="AI_REFINED">🤖 AI Refined</option>
                    <option value="ET_VALIDATED">🔵 ET Validated</option>
                    <option value="TEST_PASSED">✅ Test Passed</option>
                    <option value="TEST_FAILED">🔴 Test Failed</option>
                    <option value="DEPLOYED_PRODUCTION">🚀 Deployed Prod</option>
                  </select>
                </div>
              </div>

              {/* Ownership — 4 Dropdowns IMMER editierbar (sofort auto-save). */}
              <div style={{ marginBottom: 20 }}>
                <div
                  style={{
                    fontSize: 11,
                    fontWeight: 700,
                    color: '#9aa0a6',
                    textTransform: 'uppercase',
                    letterSpacing: '0.05em',
                    marginBottom: 6,
                  }}
                >
                  Ownership
                </div>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                  {ownerSaeulenVon(node).map((saeule) => {
                    const entwurfWert = entwurf.owners[saeule.pillar] ?? ''
                    // Optionen: Backend-Optionen; aktueller Owner immer enthalten
                    // (Fallback: gekürzte UUID, falls nicht in owner_options).
                    const optionen = ownerOptionen.some((u) => u.id === entwurfWert)
                      ? ownerOptionen
                      : entwurfWert
                        ? [{ id: entwurfWert, name: ownerNamen[entwurfWert] ?? (entwurfWert.slice(0, 12) + '…') }, ...ownerOptionen]
                        : ownerOptionen
                    return (
                      <div
                        key={saeule.pillar}
                        style={{
                          display: 'flex',
                          justifyContent: 'space-between',
                          alignItems: 'center',
                          gap: 10,
                          padding: '4px 8px',
                          borderRadius: 6,
                          fontSize: 12,
                        }}
                      >
                        <span style={{ color: '#e8eaed', flexShrink: 0 }}>{saeule.label}</span>
                        <select
                          data-testid={`fullview-owner-select-${saeule.pillar}`}
                          value={entwurfWert}
                          onChange={(e) => setzeOwner(saeule.pillar, e.target.value)}
                          title="Owner wählen — speichert sofort automatisch"
                          className="fv-inline"
                          style={{
                            flex: 1,
                            maxWidth: 260,
                            minWidth: 130,
                            fontSize: 12,
                            padding: '4px 6px',
                          }}
                        >
                          {!entwurfWert && (
                            <option value="" disabled>— nicht zugewiesen —</option>
                          )}
                          {optionen.map((u) => (
                            <option key={u.id} value={u.id}>{u.name}</option>
                          ))}
                        </select>
                      </div>
                    )
                  })}
                </div>
                <div
                  data-testid="fullview-owner-hinweis"
                  style={{ fontSize: 10, color: '#9aa0a6', marginTop: 5, lineHeight: 1.4 }}
                >
                  Owner wählen → speichert sofort automatisch.
                </div>
              </div>

              {/* Edges */}
              {detail && detail.edges.length > 0 && (
                <div style={{ marginBottom: 20 }}>
                  <div
                    style={{
                      fontSize: 11,
                      fontWeight: 700,
                      color: '#9aa0a6',
                      textTransform: 'uppercase',
                      letterSpacing: '0.05em',
                      marginBottom: 6,
                    }}
                  >
                    Beziehungen ({detail.edges.length})
                  </div>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                    {detail.edges.map((e) => {
                      const ausgehend = e.source_id === node.id
                      const zielType = ausgehend ? e.target_type : e.source_type
                      return (
                      <div
                        key={e.id}
                        title={`Typ: ${e.edge_type}\nVon: ${e.source_id}\nNach: ${e.target_id}`}
                        style={{
                          fontSize: 12,
                          color: '#e8eaed',
                          padding: '4px 8px',
                          background: '#23262c',
                          borderRadius: 4,
                        }}
                      >
                        {ausgehend ? '→' : '←'} {edgeLabel(e.edge_type)}{' '}
                        <span style={{ color: '#9aa0a6' }}>
                          ({zielType})
                        </span>
                      </div>
                      )
                    })}
                  </div>
                </div>
              )}

              {/* EU AI Act (t_b61098f8): Compliance-Sektion mit Inline-Editoren */}
              {node && (
                <div style={{ marginBottom: 20 }}>
                  <div
                    style={{
                      fontSize: 11,
                      fontWeight: 700,
                      color: '#9aa0a6',
                      textTransform: 'uppercase',
                      letterSpacing: '0.05em',
                      marginBottom: 6,
                    }}
                  >
                    🛡️ EU AI Act
                  </div>
                  <AiActEditor
                    node={node}
                    workspaceId={workspaceId}
                    onGespeichert={ladeDetail}
                    onSpeicherStatus={uebernehmeStatusVonAiAct}
                  />
                </div>
              )}

              {/* Properties */}
              {Object.keys(node.properties).length > 0 && (
                <div>
                  <div
                    style={{
                      fontSize: 11,
                      fontWeight: 700,
                      color: '#9aa0a6',
                      textTransform: 'uppercase',
                      letterSpacing: '0.05em',
                      marginBottom: 6,
                    }}
                  >
                    Eigenschaften
                  </div>
                  <pre
                    style={{
                      fontSize: 11,
                      color: '#e8eaed',
                      background: '#23262c',
                      padding: 10,
                      borderRadius: 6,
                      overflow: 'auto',
                      lineHeight: 1.4,
                    }}
                  >
                    {JSON.stringify(node.properties, null, 2)}
                  </pre>
                </div>
              )}

              {/* Änderungshistorie — ganz unten (Referenz, nicht Interaktion) */}
              {detail && detail.revisions.length > 0 && (
                <div style={{ marginBottom: 20 }}>
                  <div
                    style={{
                      fontSize: 11,
                      fontWeight: 700,
                      color: '#9aa0a6',
                      textTransform: 'uppercase',
                      letterSpacing: '0.05em',
                      marginBottom: 6,
                    }}
                  >
                    Änderungshistorie (letzte {Math.min(detail.revisions.length, 20)})
                  </div>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                    {detail.revisions.map((r) => (
                      <div
                        key={r.id}
                        style={{
                          fontSize: 11,
                          color: '#9aa0a6',
                          padding: '4px 8px',
                          background: '#23262c',
                          borderRadius: 4,
                        }}
                      >
                        <span style={{ color: '#e8eaed' }}>rev {r.rev}</span>{' '}
                        {r.change_type} · {new Date(r.changed_at).toLocaleString('de-DE')}
                        {r.changed_by && ` · ${r.changed_by.slice(0, 8)}…`}
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </>
  )
}
