/**
 * PublicVorlagen.tsx — v009 Kapitel 04 §4.2 „Public Vorlagen“ Shared-UI (t_e6bb502e).
 *
 * Wiederverwendbare Bausteine für den 1-Klick-„In meinen Workspace kopieren“-
 * Mechanismus, genutzt von:
 *   - FullView.tsx   (Per-Knoten-Button an jedem Vorlagen-Knoten)
 *   - ChatView.tsx   (📦 Public Vorlagen-Sektion in der Chat-Sidebar, v008 §5.1)
 *   - More.tsx       (📦 Public Vorlagen-Gallery im More-Menü, v008 §5.1)
 *   - UserMenu.tsx   („Alle Vorlagen kopieren“-Zeile im Workspace-Switcher)
 */
import { useState } from 'react'
import { api, type PublicCloneAntwort } from './api'
import { setzeAktivenWorkspace, WORKSPACE_CHANGED_EVENT } from './UserMenu'

/** Kontext für Clone-Aktionen: Public-Workspace + Schreib-Ziel des Users. */
export interface PubVorlagenKontext {
  /** Workspace-ID des Tier-'public'-Workspaces (null = keiner vorhanden). */
  publicWsId: string | null
  /** Erster Workspace des Users mit Schreibrolle (admin/owner/member). */
  zielWsId: string | null
  zielName: string | null
}

/** Public-Workspace + Clone-Ziel aus GET /api/workspaces ermitteln. */
export async function pubVorlagenKontext(): Promise<PubVorlagenKontext> {
  try {
    const liste = await api.workspacesListe()
    const publicWs = liste.workspaces.find(w => String(w.tier || '') === 'public') ?? null
    const ziel = liste.workspaces.find(w =>
      String(w.tier || '') !== 'public' &&
      ['admin', 'owner', 'member'].includes(String(w.role || ''))) ?? null
    return {
      publicWsId: publicWs?.id ?? null,
      zielWsId: ziel?.id ?? null,
      zielName: ziel?.name ?? null,
    }
  } catch {
    return { publicWsId: null, zielWsId: null, zielName: null }
  }
}

/**
 * Nach erfolgreichem Clone: aktiven Workspace umschalten und den Nutzer
 * in sein ⚡ AI Studio zum geklonten Knoten leiten (Konzept §4.2 Schritt 3).
 *
 * WICHTIG: Hash VOR dem WORKSPACE_CHANGED_EVENT setzen — App reagiert auf
 * das Event mit window.location.reload() (Kontext-Reload), und ein danach
 * gesetzter Hash ginge im Reload unter (t_e6bb502e: Redirect-Regression).
 */
export function wechselZuZielWorkspace(zielWsId: string, nodeId?: string | null): void {
  setzeAktivenWorkspace(zielWsId)
  if (nodeId) window.location.hash = `#/inventory/none/${nodeId}`
  window.dispatchEvent(new Event(WORKSPACE_CHANGED_EVENT))
}

/**
 * Nur Wurzel-Vorlagen in den Listen (Chat-Sidebar, More-Gallery) zeigen —
 * Konzept §4.2: „an jedem Projekt (idee / Application)". Fachliche Kinder
 * (ITComponent, DataObject, Capability …) bleiben über den Per-Knoten-
 * Button in der FullView klonbar.
 */
export const VORLAGEN_ROOT_TYPEN = new Set([
  'idee', 'Application', 'Objective', 'TechnicalStack', 'ITArchitecture', 'Project',
])

export function istVorlagenRoot(node: { node_type?: string | null }): boolean {
  return VORLAGEN_ROOT_TYPEN.has(String(node.node_type || ''))
}

/**
 * [📥 In meinen Workspace kopieren] (v009 §4.2).
 * nodeId gesetzt → nur dieser Teilbaum wird geklont; ohne nodeId alle
 * Vorlagen-Wurzelbäume (UserMenu-Verhalten).
 */
export function PublicVorlagenKopierenButton({ nodeId, zielWsId, compact, onKopiert }: {
  nodeId?: string
  zielWsId: string | null
  /** true = schmale Variante (Chat-Sidebar/Gallery-Zeilen), false = FullView-Toolbar. */
  compact?: boolean
  onKopiert?: (antwort: PublicCloneAntwort) => void
}) {
  const [beschaeftigt, setBeschaeftigt] = useState(false)
  const [status, setStatus] = useState<{ ok: boolean; text: string } | null>(null)

  if (!zielWsId) return null

  const klicken = () => {
    setBeschaeftigt(true)
    setStatus(null)
    void (async () => {
      try {
        const r = await api.publicClone(zielWsId, nodeId)
        setStatus({
          ok: true,
          text: r.kopiert > 0
            ? `✅ ${r.kopiert} Knoten (+${r.edges_kopiert} Kanten) kopiert`
            : `✅ Bereits vorhanden — keine Duplikate (übersprungen: ${r.bereits_vorhanden ?? 0})`,
        })
        onKopiert?.(r)
      } catch (e) {
        setStatus({
          ok: false,
          text: `Fehlgeschlagen: ${e instanceof Error ? e.message : String(e)}`,
        })
      } finally {
        setBeschaeftigt(false)
        setTimeout(() => setStatus(null), 5000)
      }
    })()
  }

  if (compact) {
    return (
      <button
        type="button"
        data-testid={`public-clone-btn${nodeId ? '-knoten' : ''}`}
        disabled={beschaeftigt}
        onClick={klicken}
        title="Diese Vorlage als Kopie in meinen Workspace übernehmen"
        style={{
          display: 'inline-flex', alignItems: 'center', gap: 4,
          background: 'transparent', border: '1px solid #3d5175', borderRadius: 5,
          color: '#9dc0f0', padding: '2px 7px', fontSize: 11.5,
          cursor: beschaeftigt ? 'wait' : 'pointer',
          fontFamily: 'system-ui, sans-serif', whiteSpace: 'nowrap',
          opacity: beschaeftigt ? 0.6 : 1,
        }}
      >
        <span>{beschaeftigt ? '⏳' : '📥'}</span>
        <span>Kopieren</span>
        {status && (
          <span style={{ color: status.ok ? '#7ee08a' : '#f28b82', fontSize: 10.5 }}>
            {status.ok ? '✓' : '✗'}
          </span>
        )}
      </button>
    )
  }

  return (
    <div style={{ display: 'inline-flex', flexDirection: 'column', gap: 3 }}>
      <button
        type="button"
        data-testid={`public-clone-btn${nodeId ? '-knoten' : ''}`}
        disabled={beschaeftigt}
        onClick={klicken}
        title="Vorlage als Kopie in meinen Workspace übernehmen — danach öffnet sich mein AI Studio mit der Kopie"
        style={{
          display: 'inline-flex', alignItems: 'center', gap: 6,
          background: '#1d2a45', border: '1px solid #3d5175', borderRadius: 7,
          color: '#cfe0f7', padding: '6px 12px', fontSize: 12.5, fontWeight: 500,
          cursor: beschaeftigt ? 'wait' : 'pointer',
          fontFamily: 'system-ui, sans-serif', whiteSpace: 'nowrap',
          opacity: beschaeftigt ? 0.6 : 1,
        }}
      >
        <span>{beschaeftigt ? '⏳' : '📥'}</span>
        <span>In meinen Workspace kopieren</span>
      </button>
      {status && (
        <div data-testid="public-clone-status" style={{
          fontSize: 11, padding: '3px 8px', borderRadius: 4,
          background: status.ok ? '#12331a' : '#2b1717',
          color: status.ok ? '#7ee08a' : '#f28b82',
          border: `1px solid ${status.ok ? '#2e7d32' : '#5c2b2b'}`,
        }}>{status.text}</div>
      )}
    </div>
  )
}
