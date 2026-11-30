// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * ProcessProperties (v007 Phase 1+2, Konzept §4.3/§5) — rechtes Properties-Panel
 * des Prozess-Editors:
 *
 *   Node selektiert   → Name (Label) / Beschreibung / Typ / 🔗 App- & ITC-Link
 *   Edge selektiert   → Label
 *   nichts selektiert → Prozess-Meta: Name / 🔄 Owner / Status / Beschreibung
 */
import { useEffect, useState, type CSSProperties } from 'react'
import type { EamNode, ProcessNodeType, WorkspaceMember } from './api'

/** Was im Properties-Panel gerade selektiert ist (null = Prozess-Meta). */
export type ProzessSelection =
  | { art: 'node'; id: string }
  | { art: 'edge'; id: string }
  | null

/** Typ-Metadaten (Identität mit NODE_META im Editor — Kopie ohne Zyklus). */
export const TYP_AUSWAHL: Record<ProcessNodeType, { icon: string; label: string }> = {
  startEvent: { icon: '○', label: 'Start-Event' },
  endEvent: { icon: '⬤', label: 'End-Event' },
  userTask: { icon: '▭', label: 'User-Task' },
  serviceTask: { icon: '⚙', label: 'Service-Task' },
  exclusiveGateway: { icon: '◇', label: 'XOR-Gateway' },
  parallelGateway: { icon: '✛', label: 'AND-Gateway' },
}

// Klasse-B-Lifecycle (Konzept §3.1, inkl. END_OF_LIFE — Fix S−4).
const STATUS_OPTIONEN = ['PLAN', 'ACTIVE', 'PHASE_OUT', 'END_OF_LIFE'] as const

interface Props {
  prozess: EamNode | null
  selektiert: ProzessSelection
  /** Data-Block des selektierten Graph-Knotens (label lebt im Flow-Node). */
  nodeLabel?: string
  nodeTyp?: ProcessNodeType
  nodeBeschreibung?: string
  edgeLabel?: string
  busy?: boolean
  onNodeAendern: (id: string,
                  felder: { label?: string; type?: ProcessNodeType; beschreibung?: string }) => void
  onNodeLoeschen: (id: string) => void
  onEdgeAendern: (id: string, felder: { label?: string }) => void
  onEdgeLoeschen: (id: string) => void
  /** Prozess-Meta (Name/Beschreibung/Status) speichern — Editor ruft PATCH /nodes. */
  onMetaSpeichern: (felder: { name?: string; description?: string; status?: string }) => void
  /** Prozess komplett löschen (RBAC: Admin/Owner) — Editor ruft DELETE /processes/id. */
  onProzessLoeschen: (id: string) => void
  // ---- Phase 2: EAM-Verknüpfungen + Owner ----
  /** Workspace-Applications/ITComponents für die Link-Dropdowns. */
  apps: EamNode[]
  itcs: EamNode[]
  /** Aktuelle data.linked_*-Werte des selektierten Graph-Knotens. */
  linkedApplication: string | null
  linkedItComponent: string | null
  /** Link ändern — Editor setzt data.linked_*, speichert den Graph und
   *  synchronisiert die echten Kanten (POST/DELETE /api/eam/edges). */
  onLinkedAendern: (id: string,
                    felder: { linked_application?: string | null;
                              linked_it_component?: string | null }) => void
  /** Workspace-Mitglieder (aus Members-API) für den Owner-Dropdown. */
  ownerOptionen: WorkspaceMember[]
  /** BUSINESS_OWNER-Assignment (owner_user_id) des offenen Prozesses. */
  aktuellerOwnerId: string | null
  onOwnerSetzen?: (userId: string) => void
  /** Freitext-Owner (process_graph.meta.owner) — Fallback wenn die Members-
   *  API nicht verfügbar ist (z. B. 403 für Nicht-Admins). */
  metaOwnerText?: string
  onMetaOwnerTextSpeichern?: (name: string) => void
}

const FELD: CSSProperties = {
  width: '100%', boxSizing: 'border-box', background: '#1b1e25', color: '#e8eaed',
  border: '1px solid #2a2e35', borderRadius: 6, padding: '6px 8px',
  fontSize: 12.5, fontFamily: 'system-ui, sans-serif',
}
const LABEL: CSSProperties = {
  display: 'block', fontSize: 10, color: '#6b7280',
  textTransform: 'uppercase', letterSpacing: 0.5, marginBottom: 4,
}
const BTN: CSSProperties = {
  background: '#2a3b52', color: '#e8eaed', border: '1px solid #3d5175',
  borderRadius: 6, padding: '6px 12px', fontSize: 12, cursor: 'pointer',
  fontFamily: 'system-ui, sans-serif',
}

export default function ProcessProperties({
  prozess, selektiert, nodeLabel, nodeTyp, nodeBeschreibung, edgeLabel,
  busy, onNodeAendern, onNodeLoeschen, onEdgeAendern, onEdgeLoeschen,
  onMetaSpeichern, onProzessLoeschen,
  apps, itcs, linkedApplication, linkedItComponent, onLinkedAendern,
  ownerOptionen, aktuellerOwnerId, onOwnerSetzen,
  metaOwnerText, onMetaOwnerTextSpeichern,
}: Props) {

  // ---- Prozess-Meta: lokale Form-State, re-init bei Prozesswechsel ----
  const [metaName, setMetaName] = useState(prozess?.name ?? '')
  const [metaBeschreibung, setMetaBeschreibung] = useState(prozess?.description ?? '')
  const [metaStatus, setMetaStatus] = useState(prozess?.status ?? 'PLAN')
  const [loeschenArm, setLoeschenArm] = useState(false)
  useEffect(() => {
    setMetaName(prozess?.name ?? '')
    setMetaBeschreibung(prozess?.description ?? '')
    setMetaStatus(prozess?.status ?? 'PLAN')
    setLoeschenArm(false)
  }, [prozess?.id, prozess?.name, prozess?.description, prozess?.status])

  // ---- Phase 2: Freitext-Owner synchron mit dem Graph-Meta halten ----
  const [ownerText, setOwnerText] = useState(metaOwnerText ?? '')
  useEffect(() => { setOwnerText(metaOwnerText ?? '') }, [metaOwnerText])

  /** Owner-Name auflösen (Mitgliederliste): id→„Name (E-Mail)“, sonst UUID. */
  const ownerName = (id: string | null): string => {
    if (!id) return '— (nicht gesetzt)'
    const m = ownerOptionen.find(o => o.user_id === id)
    if (m) return `${m.name || m.email || m.user_id}${m.email && m.name ? ` (${m.email})` : ''}`
    return id
  }
  /** Aktueller Owner ist gesetzt, aber fehlt in der Mitgliederliste → Hinweis. */
  const ownerFremd = aktuellerOwnerId != null &&
    !ownerOptionen.some(o => o.user_id === aktuellerOwnerId)

  // ---- Nothing selected: Prozess-Meta ----
  if (!selektiert) {
    if (!prozess) {
      return (
        <div data-testid="process-properties" style={{ padding: 16, fontSize: 12, color: '#6b7280' }}>
          Kein Prozess geöffnet — links einen Prozess wählen oder anlegen.
        </div>
      )
    }
    return (
      <div data-testid="process-properties" style={{ padding: 12, display: 'flex', flexDirection: 'column', gap: 10 }}>
        <div style={{ fontSize: 11, color: '#9aa0a6', fontWeight: 700 }}>Prozess-Metadaten</div>
        <div>
          <label style={LABEL}>Name</label>
          <input style={FELD} value={metaName} data-testid="prozess-meta-name"
                 onChange={e => setMetaName(e.target.value)} />
        </div>
        <div>
          <label style={LABEL}>Beschreibung</label>
          <textarea style={{ ...FELD, minHeight: 60 }} value={metaBeschreibung}
            onChange={e => setMetaBeschreibung(e.target.value)} />
        </div>
        <div>
          <label style={LABEL}>Status</label>
          <select style={FELD} value={metaStatus} data-testid="prozess-meta-status"
                  onChange={e => setMetaStatus(e.target.value)}>
            {STATUS_OPTIONEN.map(s => <option key={s} value={s}>{s}</option>)}
          </select>
        </div>
        <div>
          <label style={LABEL}>🔄 Owner</label>
          {ownerOptionen.length > 0 ? (
            <>
              <select style={FELD} data-testid="prozess-meta-owner"
                      value={aktuellerOwnerId ?? ''} disabled={busy}
                      onChange={e => { if (onOwnerSetzen) onOwnerSetzen(e.target.value) }}>
                <option value="">— keiner —</option>
                {ownerOptionen.map(m => (
                  <option key={m.user_id} value={m.user_id}>
                    {m.name || m.email || m.user_id}
                  </option>
                ))}
              </select>
              {aktuellerOwnerId != null && (
                <div style={{ marginTop: 2, fontSize: 10.5, color: ownerFremd ? '#f59e0b' : '#6b7280' }}>
                  {ownerFremd
                    ? `⚠ Owner gesetzt, nicht in Mitgliederliste (${aktuellerOwnerId.slice(0, 8)}…)`
                    : `Zugewiesen als UUID ${aktuellerOwnerId.slice(0, 8)}…`}
                </div>
              )}
            </>
          ) : (
            <div style={{ display: 'flex', gap: 6 }}>
              <input style={FELD} data-testid="prozess-meta-owner-text" value={ownerText}
                     placeholder="Owner-Name (Freitext)" disabled={busy}
                     onChange={e => setOwnerText(e.target.value)} />
              <button type="button" style={BTN} disabled={busy}
                      data-testid="prozess-meta-owner-speichern"
                      onClick={() => onMetaOwnerTextSpeichern?.(ownerText)}>💾</button>
            </div>
          )}
          {prozess?.business_owner_id && (
            <div style={{ marginTop: 2, fontSize: 10.5, color: '#6b7280' }}>
              Business Owner (UUID): {ownerName(prozess.business_owner_id)}
            </div>
          )}
        </div>
        <button type="button" style={BTN} disabled={busy} data-testid="prozess-meta-speichern"
                onClick={() => onMetaSpeichern({
                  name: metaName.trim() || undefined,
                  description: metaBeschreibung || undefined,
                  status: metaStatus,
                })}>💾 Metadaten speichern</button>
        <div style={{ borderBottom: '1px solid #2a2e35', margin: '6px 0' }} />
        {!loeschenArm ? (
          <button type="button"
                  style={{ ...BTN, background: '#3b1c22', borderColor: '#6e2a35', color: '#f3a5b0' }}
                  disabled={busy}
                  data-testid="prozess-loeschen"
                  title="Prozess löschen (Soft-Delete) — zweimal klicken zum Bestätigen"
                  onClick={() => setLoeschenArm(true)}>🗑 Prozess löschen</button>
        ) : (
          <div style={{ display: 'flex', gap: 6 }}>
            <button type="button"
                    style={{ ...BTN, background: '#ef4435', borderColor: '#ef4435', color: '#fff', flex: 1 }}
                    disabled={busy}
                    data-testid="prozess-loeschen-bestaetigen"
                    onClick={() => { setLoeschenArm(false); onProzessLoeschen(prozess.id) }}>
              Wirklich löschen
            </button>
            <button type="button" style={BTN} disabled={busy}
                    onClick={() => setLoeschenArm(false)}>Abbrechen</button>
          </div>
        )}
      </div>
    )
  }

  // ---- Edge selected: Label ----
  if (selektiert.art === 'edge') {
    return (
      <div data-testid="process-properties" style={{ padding: 12, display: 'flex', flexDirection: 'column', gap: 10 }}>
        <div style={{ fontSize: 11, color: '#9aa0a6', fontWeight: 700 }}>Sequence-Flow</div>
        <div>
          <label style={LABEL}>Label (z. B. „ja“ / „nein“)</label>
          <input style={FELD} value={edgeLabel ?? ''} data-testid="edge-label"
                 onChange={e => onEdgeAendern(selektiert.id, { label: e.target.value })} />
        </div>
        <button type="button"
                style={{ ...BTN, background: '#3b1c22', borderColor: '#6e2a35', color: '#f3a5b0' }}
                disabled={busy} data-testid="edge-loeschen"
                onClick={() => onEdgeLoeschen(selektiert.id)}>🗑 Flow löschen</button>
      </div>
    )
  }

  // ---- Node selected: Name / Typ / Beschreibung / 🔗 Verknüpfungen ----
  const istTask = nodeTyp === 'userTask' || nodeTyp === 'serviceTask'
  return (
    <div data-testid="process-properties" style={{ padding: 12, display: 'flex', flexDirection: 'column', gap: 10 }}>
      <div style={{ fontSize: 11, color: '#9aa0a6', fontWeight: 700 }}>
        {nodeTyp ? TYP_AUSWAHL[nodeTyp].icon : ''} Element {selektiert.id}
      </div>
      <div>
        <label style={LABEL}>Name</label>
        <input style={FELD} value={nodeLabel ?? ''} data-testid="node-label"
               onChange={e => onNodeAendern(selektiert.id, { label: e.target.value })} />
      </div>
      <div>
        <label style={LABEL}>Typ</label>
        <select style={FELD} value={nodeTyp ?? 'userTask'} data-testid="node-typ"
                onChange={e => onNodeAendern(selektiert.id, { type: e.target.value as ProcessNodeType })}>
          {(Object.keys(TYP_AUSWAHL) as ProcessNodeType[]).map(t => (
            <option key={t} value={t}>{TYP_AUSWAHL[t].icon} {TYP_AUSWAHL[t].label}</option>
          ))}
        </select>
      </div>
      <div>
        <label style={LABEL}>Beschreibung</label>
        <textarea style={{ ...FELD, minHeight: 60 }} value={nodeBeschreibung ?? ''}
                  data-testid="node-beschreibung"
                  onChange={e => onNodeAendern(selektiert.id, { beschreibung: e.target.value })} />
      </div>
      {istTask && (
        <div>
          <label style={LABEL}>🔗 Verknüpfte Application</label>
          {(apps.length > 0 || linkedApplication) ? (
            <div style={{ fontSize: 10.5, color: '#6b7280', marginBottom: 2 }}>
              {linkedApplication
                ? apps.some(a => a.id === linkedApplication)
                  ? 'Verknüpft — Auswahl unten ändern/löschen'
                  : '⚠ Verknüpfung auf Objekt außerhalb der App-Liste'
                : 'Task mit Application verknüpfen (erzeugt EAM-Kante)'}
            </div>
          ) : null}
          <select style={FELD} data-testid="node-linked-app" value={linkedApplication ?? ''}
                  disabled={busy}
                  onChange={e => onLinkedAendern(selektiert.id, { linked_application: e.target.value || null })}>
            <option value="">— keine —</option>
            {apps.map(a => <option key={a.id} value={a.id}>🟦 {a.name}</option>)}
          </select>
        </div>
      )}
      {nodeTyp === 'serviceTask' && (
        <div>
          <label style={LABEL}>🔗 Verknüpfte IT Component</label>
          <select style={FELD} data-testid="node-linked-itc" value={linkedItComponent ?? ''}
                  disabled={busy}
                  onChange={e => onLinkedAendern(selektiert.id, { linked_it_component: e.target.value || null })}>
            <option value="">— keine —</option>
            {itcs.map(i => <option key={i.id} value={i.id}>🧩 {i.name}</option>)}
          </select>
        </div>
      )}
      <button type="button"
              style={{ ...BTN, background: '#3b1c22', borderColor: '#6e2a35', color: '#f3a5b0' }}
              disabled={busy} data-testid="node-loeschen"
              onClick={() => onNodeLoeschen(selektiert.id)}>🗑 Element löschen</button>
    </div>
  )
}
