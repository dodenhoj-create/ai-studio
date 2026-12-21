// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

// More-Menü (Sprint 4.3, v005-rev2 §9.4): Governance-Tools für Enterprise
// Architecture — jetzt mit echten EAM-Daten (routers/more_v2.py) statt Stubs.
//
// Seiten (Hash-Routing):
//   #/more/todos              → To-Dos & Action Items (echte Daten: Seals, Owner, Drift)
//   #/more/surveys            → Surveys: Rezertifizierungs-Kampagnen
//   #/more/presentations      → Presentations: Live-Präsentationsmappen
//   #/more/decisions          → Architecture Decisions ADR Register
//   #/more/sbom               → SBOM: CycloneDX/SPDX-Explorer
//   #/more/reference-catalog  → Reference Catalog: Technopedia/SAP/AI
//   #/more/portals            → Portals: Fachbereichs-Self-Service
//   #/more/extensions         → Extension Hub & MCP Registry (Coming Soon)
//   #/more/public-vorlagen     → Public Vorlagen-Gallery (v008 §5.1, t_e6bb502e)
//
// Datenquelle: Mock-Daten vom Backend (/api/more/*) mit TODO-Markern.
// Sobald das EAM-Schema (Task t_c19967a5) steht, werden sie durch echte
// `/api/eam/*`-Endpoints ersetzt — die Komponenten-Struktur bleibt gleich.

import { useCallback, useEffect, useState } from 'react'
import { api, authHeader, type EamNode } from './api'
import { PublicVorlagenKopierenButton, pubVorlagenKontext, wechselZuZielWorkspace, istVorlagenRoot } from './PublicVorlagen'

// ------------------------------------------------------------------ Typen

export type MoreModul =
  | 'todos' | 'surveys' | 'presentations' | 'decisions'
  | 'sbom' | 'reference-catalog' | 'portals' | 'extensions'
  | 'public-vorlagen'

interface MoreTodo {
  id: string
  titel: string
  quelle: string
  status: string
  prioritaet: string
  objekt_id?: string | null
  beschreibung?: string
  erstellt?: string
  faellig?: string | null
}

interface MoreDecision {
  id: string
  titel: string
  status: string
  kontext?: string
  entscheidung?: string
  folgen?: string
  objekt_id?: string | null
  erstellt?: string
  tags?: string[]
}

// Sprint 4.3: EAM-Workspace (Dev-Workspace, identisch zu Inventory/Dashboards)
const MORE_WS = '00000000-0000-0000-0000-000000000001'

interface SurveyKampagne {
  id: string
  titel: string
  beschreibung?: string
  fragebogen: string[]
  status: string
  faellig?: string | null
  ziel_gesamt?: number
  ziel_beantwortet?: number
  offen_fuer?: string[]
  erstellt?: string
}

interface SbomEintrag {
  application: string
  application_id: string
  idee_oid: string
  format: string
  komponenten: number
  python: number
  npm: number
  komponenten_liste: string[]
  ki_pakete: string[]
  generiert_am: string
}

interface KatalogEintrag {
  quelle: string
  name: string
  kategorie: string
  lifecycle: string
  beschreibung?: string
}

interface PortalEintrag {
  id: string
  name: string
  beschreibung: string | null
  applications: { id: string; name: string; status: string }[]
}

interface PresentationMappe {
  id: string
  titel: string
  folgen: { typ: string; ref: string }[]
  am?: string
}

interface ExtensionsAntwort {
  intern: { name: string; endpoint: string; tools: number;
            tool_namen: string[]; status: string;
            aktive_sessions?: number }
  extern: { name: string; typ: string; endpoint: string; status: string }[]
  registriert: Record<string, unknown>[]
}

// ------------------------------------------------------------------ Meta

/** Label, Icon und Beschreibung je More-Modul. */
export const MORE_META: Record<MoreModul, { label: string; icon: string; hinweis: string; pfad: string }> = {
  todos: {
    label: 'To-Dos & Action Items',
    icon: '✅',
    hinweis: 'Aus gebrochenen Quality Seals, Board-Auflagen, fehlenden Ownern und Drift-Alerts.',
    pfad: '#/more/todos',
  },
  surveys: {
    label: 'Surveys',
    icon: '📋',
    hinweis: 'Kampagnen-Engine für Compliance-Umfragen (DSGVO, KRITIS, AI Act).',
    pfad: '#/more/surveys',
  },
  presentations: {
    label: 'Presentations',
    icon: '📊',
    hinweis: 'Live-Präsentationsmappen für Board/Vorstand.',
    pfad: '#/more/presentations',
  },
  decisions: {
    label: 'Architecture Decisions (ADR)',
    icon: '⚖️',
    hinweis: 'Alle Architektur-Board-Entscheidungen mit Auflagenerfüllung.',
    pfad: '#/more/decisions',
  },
  sbom: {
    label: 'SBOM',
    icon: '🧬',
    hinweis: 'CycloneDX/SPDX Explorer mit CVE-Blast-Radius.',
    pfad: '#/more/sbom',
  },
  'reference-catalog': {
    label: 'Reference Catalog',
    icon: '📚',
    hinweis: 'Technopedia, SAP Reference und AI Catalog.',
    pfad: '#/more/reference-catalog',
  },
  portals: {
    label: 'Portals',
    icon: '🏢',
    hinweis: 'Self-Service-Portale für Fachbereiche.',
    pfad: '#/more/portals',
  },
  extensions: {
    label: 'Extension Hub & MCP Registry',
    icon: '🔌',
    hinweis: 'Cloud-Connectoren und MCP-Server-Tools.',
    pfad: '#/more/extensions',
  },
  'public-vorlagen': {
    label: 'Public Vorlagen-Gallery',
    icon: '📦',
    hinweis: 'Referenz-Architekturen, Stacks und TOGAF-Bäume — 1-Klick-Kopie in den eigenen Workspace.',
    pfad: '#/more/public-vorlagen',
  },
}

const MORE_ORDNUNG: MoreModul[] = [
  'todos', 'surveys', 'presentations', 'decisions',
  'sbom', 'reference-catalog', 'portals', 'extensions',
  'public-vorlagen',
]

// ------------------------------------------------------------------ Styles

const CHIP_BASE: React.CSSProperties = {
  fontSize: 10, color: '#9aa0a6', background: 'rgba(154,160,166,.12)',
  border: '1px solid rgba(154,160,166,.35)', borderRadius: 4,
  padding: '0 5px', whiteSpace: 'nowrap', lineHeight: '15px',
}

const CARD: React.CSSProperties = {
  background: '#1e2128', border: '1px solid #2a2e35', borderRadius: 8,
  padding: '14px 18px', marginBottom: 10,
}

const BTN_BACK: React.CSSProperties = {
  background: '#23262c', color: '#e8eaed', border: '1px solid #2a2e35',
  borderRadius: 6, padding: '5px 10px', fontSize: 12, cursor: 'pointer',
}

const PRIO_FARBE: Record<string, string> = {
  hoch: '#ef4444',
  mittel: '#fbbf24',
  niedrig: '#9aa0a6',
}

const TODO_STATUS_FARBE: Record<string, string> = {
  offen: '#fbbf24',
  'in-arbeit': '#4c8bf5',
  erledigt: '#22c55e',
}

const DECISION_STATUS_FARBE: Record<string, string> = {
  vorgeschlagen: '#fbbf24',
  angenommen: '#4c8bf5',
  abgelehnt: '#ef4444',
  umgesetzt: '#22c55e',
}

const QUELLE_LABEL: Record<string, string> = {
  'quality-seal': 'Quality Seal',
  'board-auflage': 'Board-Auflage',
  'owner-fehlt': 'Owner fehlt',
  'drift-alert': 'Drift-Alert',
}

// ------------------------------------------------------------------ Haupt-View

interface Props {
  modul: MoreModul
}

export default function More({ modul }: Props) {
  return (
    <div style={{
      flex: 1, overflow: 'auto',
      padding: '24px 28px',
      fontFamily: 'system-ui, sans-serif', color: '#e8eaed',
      maxWidth: 1100,
    }}>
      {modul === 'todos' && <TodosSeite />}
      {modul === 'decisions' && <DecisionsSeite />}
      {modul === 'surveys' && <SurveysSeite />}
      {modul === 'presentations' && <PresentationsSeite />}
      {modul === 'sbom' && <SbomSeite />}
      {modul === 'reference-catalog' && <KatalogSeite />}
      {modul === 'portals' && <PortalsSeite />}
      {modul === 'extensions' && <ExtensionsSeite />}
      {modul === 'public-vorlagen' && <PublicVorlagenSeite />}
    </div>
  )
}

// ------------------------------------------------------------------ generische Fetch-Helper

async function hole<T>(url: string): Promise<T> {
  const r = await fetch(url, {
    headers: { 'Content-Type': 'application/json', ...authHeader() },
  })
  if (!r.ok) throw new Error(`${r.status}: ${await r.text()}`)
  return await r.json() as T
}

async function poste<T>(url: string, body: Record<string, unknown>): Promise<T> {
  const r = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeader() },
    body: JSON.stringify(body),
  })
  if (!r.ok) throw new Error(`${r.status}: ${await r.text()}`)
  return await r.json() as T
}

// ------------------------------------------------------------------ Surveys-Seite (Sprint 4.3)

function SurveysSeite() {
  const [kampagnen, setKampagnen] = useState<SurveyKampagne[] | null>(null)
  const [fehler, setFehler] = useState('')
  const [titel, setTitel] = useState('')
  const [fragen, setFragen] = useState('Hat der Owner die DSGVO-Auflagen geprüft?\nIst der Quality Seal aktuell?\nGibt es offene KRITIS-Punkte?')
  const [anlegen, setAnlegen] = useState(false)

  const laden = useCallback(async () => {
    try {
      const d = await hole<{ kampagnen: SurveyKampagne[] }>(
        `/api/more/surveys?workspace_id=${MORE_WS}`)
      setKampagnen(d.kampagnen)
      setFehler('')
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
      setKampagnen([])
    }
  }, [])

  useEffect(() => { void laden() }, [laden])

  const kampagneAnlegen = async () => {
    try {
      await poste('/api/more/surveys', {
        workspace_id: MORE_WS,
        titel,
        fragebogen: fragen.split('\n').map(s => s.trim()).filter(Boolean),
        ziel_typen: ['Application', 'ITArchitecture'],
      })
      setTitel('')
      setAnlegen(false)
      await laden()
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    }
  }

  return (
    <div data-testid="more-surveys">
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 18 }}>
        <h1 style={{ fontSize: 22, margin: 0 }}>📋 Surveys</h1>
        <button data-testid="more-surveys-anlegen" onClick={() => setAnlegen(!anlegen)} style={BTN_BACK}>
          {anlegen ? 'Abbrechen' : '+ Kampagne'}
        </button>
      </div>
      <p style={{ fontSize: 12, color: '#9aa0a6', marginBottom: 16 }}>
        Kampagnen-Engine für Rezertifizierung: personalisierte Fragebögen je Owner.
      </p>
      {fehler && <div style={{ ...CARD, color: '#f87171' }}>Fehler: {fehler}</div>}
      {anlegen && (
        <div style={CARD}>
          <input data-testid="more-surveys-titel" value={titel} onChange={e => setTitel(e.target.value)}
            placeholder="Kampagnen-Titel (z.B. DSGVO-Rezertifizierung Q1 2027)" style={{
              width: '100%', background: '#14161a', color: '#e8eaed',
              border: '1px solid #3d5175', borderRadius: 6, padding: '6px 8px', marginBottom: 8,
            }} />
          <textarea data-testid="more-surveys-fragen" value={fragen} onChange={e => setFragen(e.target.value)}
            rows={4} style={{
              width: '100%', background: '#14161a', color: '#e8eaed',
              border: '1px solid #3d5175', borderRadius: 6, padding: '6px 8px', marginBottom: 8,
            }} />
          <button data-testid="more-surveys-speichern" onClick={kampagneAnlegen} disabled={!titel}
            style={{ ...BTN_BACK, opacity: titel ? 1 : 0.5 }}>Kampagne anlegen</button>
        </div>
      )}
      {kampagnen === null && !fehler && <div style={{ color: '#6b7280', fontSize: 13 }}>Lade Kampagnen…</div>}
      {kampagnen !== null && kampagnen.length === 0 && (
        <div style={{ color: '#6b7280', fontSize: 13 }}>Noch keine Kampagnen.</div>
      )}
      {(kampagnen ?? []).map(k => {
        const prozent = (k.ziel_gesamt ?? 0) > 0
          ? Math.round(100 * (k.ziel_beantwortet ?? 0) / k.ziel_gesamt!)
          : 0
        return (
          <div key={k.id} data-testid={`more-survey-${k.id}`} style={CARD}>
            <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
              <span style={{ ...CHIP_BASE, color: k.status === 'aktiv' ? '#4ade80' : '#9aa0a6',
                borderColor: k.status === 'aktiv' ? '#22c55e' : 'rgba(154,160,166,.35)' }}>{k.status}</span>
              <span style={{ ...CHIP_BASE }}>{k.fragebogen.length} Fragen</span>
              {k.faellig && <span style={{ ...CHIP_BASE }}>fällig {k.faellig}</span>}
              <span style={{ ...CHIP_BASE, marginLeft: 'auto' }}>{k.erstellt}</span>
            </div>
            <div style={{ fontSize: 14, fontWeight: 600, marginTop: 6 }}>{k.titel}</div>
            {k.beschreibung && <div style={{ fontSize: 12, color: '#9aa0a6', marginTop: 3 }}>{k.beschreibung}</div>}
            {k.status === 'aktiv' && typeof k.ziel_gesamt === 'number' && (
              <div style={{ marginTop: 8 }}>
                <div style={{ fontSize: 11, color: '#9aa0a6', marginBottom: 4 }}>
                  Rezertifizierung: {k.ziel_beantwortet ?? 0}/{k.ziel_gesamt} beantwortet ({prozent}%)
                </div>
                <div style={{ height: 6, background: '#2a2e35', borderRadius: 3 }}>
                  <div style={{ height: 6, borderRadius: 3, width: `${prozent}%`,
                    background: prozent >= 100 ? '#22c55e' : '#4c8bf5' }} />
                </div>
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}

// ------------------------------------------------------------------ Presentations-Seite (Sprint 4.3)

function PresentationsSeite() {
  const [mappen, setMappen] = useState<PresentationMappe[] | null>(null)
  const [vorlagen, setVorlagen] = useState<{ id: string; titel: string; folgen: { typ: string; ref: string }[] }[]>([])
  const [fehler, setFehler] = useState('')

  const laden = useCallback(async () => {
    try {
      const d = await hole<{ mappen: PresentationMappe[];
                             vorlagen: { id: string; titel: string; folgen: { typ: string; ref: string }[] }[] }>(
        `/api/more/presentations?workspace_id=${MORE_WS}`)
      setMappen(d.mappen)
      setVorlagen(d.vorlagen)
      setFehler('')
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
      setMappen([])
    }
  }, [])

  useEffect(() => { void laden() }, [laden])

  const mappeErstellen = async (vorlageId: string) => {
    try {
      const vorlage = vorlagen.find(v => v.id === vorlageId)
      await poste('/api/more/presentations', {
        titel: vorlage?.titel ?? 'Präsentation',
        vorlage: vorlageId, workspace_id: MORE_WS, folgen: vorlage?.folgen ?? [],
      })
      await laden()
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    }
  }

  return (
    <div data-testid="more-presentations">
      <h1 style={{ fontSize: 22, margin: '0 0 8px' }}>📊 Presentations</h1>
      <p style={{ fontSize: 12, color: '#9aa0a6', marginBottom: 16 }}>
        Live-Präsentationsmappen: Dashboards + Drift + ADR — ohne PowerPoint.
      </p>
      {fehler && <div style={{ ...CARD, color: '#f87171' }}>Fehler: {fehler}</div>}
      <div style={{ marginBottom: 16 }}>
        {(vorlagen).map(v => (
          <button key={v.id} data-testid={`more-presentations-vorlage-${v.id}`} onClick={() => mappeErstellen(v.id)}
            style={{ ...BTN_BACK, marginRight: 8 }}>
            + Mappe: {v.titel}
          </button>
        ))}
      </div>
      {mappen === null && !fehler && <div style={{ color: '#6b7280', fontSize: 13 }}>Lade Mappen…</div>}
      {mappen !== null && mappen.length === 0 && (
        <div style={{ color: '#6b7280', fontSize: 13 }}>Noch keine Präsentationsmappen.</div>
      )}
      {(mappen ?? []).map(m => (
        <div key={m.id} data-testid={`more-presentation-${m.id}`} style={CARD}>
          <div style={{ fontSize: 14, fontWeight: 600 }}>{m.titel}</div>
          <div style={{ fontSize: 12, color: '#9aa0a6', marginTop: 4 }}>
            {m.folgen.map(f => f.typ).join(' → ')}
          </div>
        </div>
      ))}
    </div>
  )
}

// ------------------------------------------------------------------ SBOM-Seite (Sprint 4.3)

function SbomSeite() {
  const [sboms, setSboms] = useState<SbomEintrag[] | null>(null)
  const [fehler, setFehler] = useState('')

  const laden = useCallback(async () => {
    try {
      const d = await hole<{ sboms: SbomEintrag[] }>(`/api/more/sbom?workspace_id=${MORE_WS}`)
      setSboms(d.sboms)
      setFehler('')
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
      setSboms([])
    }
  }, [])

  useEffect(() => { void laden() }, [laden])

  return (
    <div data-testid="more-sbom">
      <h1 style={{ fontSize: 22, margin: '0 0 8px' }}>🧬 SBOM</h1>
      <p style={{ fontSize: 12, color: '#9aa0a6', marginBottom: 16 }}>
        CycloneDX-artiger Explorer: Dependencies aus code-Artefakten der KI-Studio-Projekte,
        verknüpft mit den Application-Fact-Sheets.
      </p>
      {fehler && <div style={{ ...CARD, color: '#f87171' }}>Fehler: {fehler}</div>}
      {sboms === null && !fehler && <div style={{ color: '#6b7280', fontSize: 13 }}>Scanne Code-Artefakte…</div>}
      {sboms !== null && sboms.length === 0 && (
        <div style={{ color: '#6b7280', fontSize: 13 }}>
          Keine gekoppelten Projekte mit Dependencies (erst Bridge-Initialize + Sync).
        </div>
      )}
      {(sboms ?? []).map(s => (
        <div key={s.application_id} data-testid={`more-sbom-${s.application_id}`} style={CARD}>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
            <span style={{ ...CHIP_BASE }}>{s.format}</span>
            <span style={{ ...CHIP_BASE }}>{s.komponenten} Komponenten</span>
            <span style={{ ...CHIP_BASE }}>Python {s.python}</span>
            <span style={{ ...CHIP_BASE }}>npm {s.npm}</span>
            {s.ki_pakete.length > 0 && (
              <span style={{ ...CHIP_BASE, color: '#fbbf24', borderColor: '#fbbf24' }}>
                KI: {s.ki_pakete.join(', ')}
              </span>
            )}
          </div>
          <div style={{ fontSize: 14, fontWeight: 600, marginTop: 6 }}>{s.application}</div>
          <div style={{ fontSize: 11, color: '#6b7280', marginTop: 4, fontFamily: 'monospace' }}>
            {s.komponenten_liste.slice(0, 20).join(' · ')}
          </div>
        </div>
      ))}
    </div>
  )
}

// ------------------------------------------------------------------ Katalog-Seite (Sprint 4.3)

function KatalogSeite() {
  const [eintraege, setEintraege] = useState<KatalogEintrag[] | null>(null)
  const [fehler, setFehler] = useState('')
  const [q, setQ] = useState('')

  const laden = useCallback(async () => {
    try {
      const d = await hole<{ eintraege: KatalogEintrag[] }>(
        `/api/more/reference-catalog?workspace_id=${MORE_WS}${q ? `&q=${encodeURIComponent(q)}` : ''}`)
      setEintraege(d.eintraege)
      setFehler('')
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
      setEintraege([])
    }
  }, [q])

  useEffect(() => { void laden() }, [laden])

  return (
    <div data-testid="more-reference-catalog">
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 18 }}>
        <h1 style={{ fontSize: 22, margin: 0 }}>📚 Reference Catalog</h1>
        <input data-testid="more-catalog-suche" value={q} onChange={e => setQ(e.target.value)}
          placeholder="Technologie suchen…" style={{
            marginLeft: 'auto', background: '#14161a', color: '#e8eaed',
            border: '1px solid #3d5175', borderRadius: 6, padding: '5px 8px', fontSize: 12,
          }} />
      </div>
      <p style={{ fontSize: 12, color: '#9aa0a6', marginBottom: 16 }}>
        Technopedia/SAP/AI-Katalog + eigene Inventory-Technologien.
      </p>
      {fehler && <div style={{ ...CARD, color: '#f87171' }}>Fehler: {fehler}</div>}
      {eintraege === null && !fehler && <div style={{ color: '#6b7280', fontSize: 13 }}>Lade Katalog…</div>}
      {(eintraege ?? []).map((e, i) => (
        <div key={`${e.name}-${i}`} style={CARD}>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
            <span style={{ ...CHIP_BASE }}>{e.quelle}</span>
            <span style={{ ...CHIP_BASE }}>{e.kategorie}</span>
            <span style={{ ...CHIP_BASE, color: e.lifecycle === 'Adopt' ? '#4ade80'
              : e.lifecycle === 'Hold' ? '#f87171' : '#9aa0a6' }}>{e.lifecycle}</span>
          </div>
          <div style={{ fontSize: 14, fontWeight: 600, marginTop: 6 }}>{e.name}</div>
          {e.beschreibung && <div style={{ fontSize: 12, color: '#9aa0a6', marginTop: 3 }}>{e.beschreibung}</div>}
        </div>
      ))}
    </div>
  )
}

// ------------------------------------------------------------------ Portals-Seite (Sprint 4.3)

function PortalsSeite() {
  const [portals, setPortals] = useState<PortalEintrag[] | null>(null)
  const [fehler, setFehler] = useState('')

  const laden = useCallback(async () => {
    try {
      const d = await hole<{ portals: PortalEintrag[] }>(`/api/more/portals?workspace_id=${MORE_WS}`)
      setPortals(d.portals)
      setFehler('')
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
      setPortals([])
    }
  }, [])

  useEffect(() => { void laden() }, [laden])

  return (
    <div data-testid="more-portals">
      <h1 style={{ fontSize: 22, margin: '0 0 8px' }}>🏢 Portals</h1>
      <p style={{ fontSize: 12, color: '#9aa0a6', marginBottom: 16 }}>
        Self-Service-Ansichten je Fachbereich (BusinessCapability → zugeordnete Applications).
      </p>
      {fehler && <div style={{ ...CARD, color: '#f87171' }}>Fehler: {fehler}</div>}
      {portals === null && !fehler && <div style={{ color: '#6b7280', fontSize: 13 }}>Lade Portale…</div>}
      {portals !== null && portals.length === 0 && (
        <div style={{ color: '#6b7280', fontSize: 13 }}>Keine BusinessCapabilities im Inventory.</div>
      )}
      {(portals ?? []).map(p => (
        <div key={p.id} data-testid={`more-portal-${p.name}`} style={CARD}>
          <div style={{ fontSize: 14, fontWeight: 600 }}>{p.name}</div>
          {p.beschreibung && <div style={{ fontSize: 12, color: '#9aa0a6', marginTop: 3 }}>{p.beschreibung}</div>}
          <div style={{ marginTop: 8, fontSize: 12 }}>
            {p.applications.length === 0 && <span style={{ color: '#6b7280' }}>Noch keine Applications zugeordnet.</span>}
            {p.applications.map(a => (
              <span key={a.id} style={{ ...CHIP_BASE, marginRight: 4, color: '#4c8bf5' }}>
                {a.name} ({a.status})
              </span>
            ))}
          </div>
        </div>
      ))}
    </div>
  )
}

// ------------------------------------------------------------------ Extensions-Seite (Sprint 4.3)

function ExtensionsSeite() {
  const [daten, setDaten] = useState<ExtensionsAntwort | null>(null)
  const [fehler, setFehler] = useState('')

  const laden = useCallback(async () => {
    try {
      const d = await hole<ExtensionsAntwort>('/api/more/extensions')
      setDaten(d)
      setFehler('')
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    }
  }, [])

  useEffect(() => { void laden() }, [laden])

  return (
    <div data-testid="more-extensions">
      <h1 style={{ fontSize: 22, margin: '0 0 8px' }}>🔌 Extension Hub &amp; MCP Registry</h1>
      <p style={{ fontSize: 12, color: '#9aa0a6', marginBottom: 16 }}>
        MCP-Server-Tools, Connector-Verwaltung und A2A-Runner.
        MCP-Endpoint: <code style={{ color: '#4c8bf5' }}>http://localhost:8081/mcp/v1/sse</code>
      </p>
      {fehler && <div style={{ ...CARD, color: '#f87171' }}>Fehler: {fehler}</div>}
      {daten === null && !fehler && <div style={{ color: '#6b7280', fontSize: 13 }}>Lade Extensions…</div>}
      {daten && (
        <>
          <div data-testid="more-extensions-intern" style={CARD}>
            <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
              <span style={{ ...CHIP_BASE, color: '#4ade80', borderColor: '#22c55e' }}>{daten.intern.status}</span>
              <span style={{ ...CHIP_BASE }}>{daten.intern.tools} Tools</span>
              {typeof daten.intern.aktive_sessions === 'number' && (
                <span style={{ ...CHIP_BASE }}>{daten.intern.aktive_sessions} Sessions</span>
              )}
            </div>
            <div style={{ fontSize: 14, fontWeight: 600, marginTop: 6 }}>{daten.intern.name}</div>
            <div style={{ fontSize: 11, color: '#6b7280', marginTop: 4, fontFamily: 'monospace' }}>
              {daten.intern.tool_namen.join(' · ')}
            </div>
          </div>
          {(daten.extern).map(e => (
            <div key={e.name} style={CARD}>
              <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                <span style={{ ...CHIP_BASE }}>{e.typ}</span>
                <span style={{ ...CHIP_BASE, color: e.status === 'live' ? '#4ade80' : '#f87171' }}>{e.status}</span>
              </div>
              <div style={{ fontSize: 14, fontWeight: 600, marginTop: 6 }}>{e.name}</div>
              <div style={{ fontSize: 11, color: '#6b7280', fontFamily: 'monospace', marginTop: 2 }}>{e.endpoint}</div>
            </div>
          ))}
        </>
      )}
    </div>
  )
}

// ------------------------------------------------------------------ Navigation

/** Sub-Navigation innerhalb von More (linker Rand). */
export function MoreNav({ aktiv }: { aktiv: MoreModul }) {
  return (
    <nav style={{
      width: 230, minWidth: 230, flexShrink: 0,
      borderRight: '1px solid #2a2e35',
      padding: '20px 12px',
      overflowY: 'auto',
      background: '#17191e',
      fontFamily: 'system-ui, sans-serif',
    }}>
      <div style={{
        fontSize: 11, color: '#9aa0a6', textTransform: 'uppercase',
        letterSpacing: '0.06em', marginBottom: 8, paddingLeft: 6,
      }}>Governance</div>
      {MORE_ORDNUNG.map(m => {
        const meta = MORE_META[m]
        const istAktiv = m === aktiv
        return (
          <a
            key={m}
            href={meta.pfad}
            data-testid={`more-nav-${m}`}
            title={meta.hinweis}
            style={{
              display: 'block',
              padding: '7px 10px',
              marginBottom: 2,
              borderRadius: 6,
              fontSize: 13,
              color: istAktiv ? '#4c8bf5' : '#e8eaed',
              background: istAktiv ? '#23262c' : 'transparent',
              textDecoration: 'none',
              fontWeight: istAktiv ? 700 : 400,
              border: istAktiv ? '1px solid #2a2e35' : '1px solid transparent',
              cursor: 'pointer',
            }}
          >
            {meta.icon} {meta.label}
          </a>
        )
      })}
    </nav>
  )
}

// ---------------------------------------------------- Public Vorlagen-Gallery
// t_e6bb502e (v008 §5.1 Z.290 + §4.2): More-Menü-Gallery der Public-
// Vorlagen. Listet die Wurzel-Vorlagen aus dem Tier-'public'-Workspace,
// je Vorlage ein 1-Klick-Deep-Clone in den eigenen Workspace (mit
// kanban_tasks-Audit-Eintrag) + Weiterleitung ins eigene AI Studio.

function PublicVorlagenSeite() {
  const [items, setItems] = useState<EamNode[] | null>(null)
  const [zielWsId, setZielWsId] = useState<string | null>(null)
  const [publicWsId, setPublicWsId] = useState<string | null>(null)
  const [fehler, setFehler] = useState('')

  const laden = useCallback(async () => {
    try {
      const k = await pubVorlagenKontext()
      setZielWsId(k.zielWsId)
      setPublicWsId(k.publicWsId)
      if (!k.publicWsId) {
        setItems([])
        setFehler('')
        return
      }
      const inv = await api.eamInventory(k.publicWsId, { limit: 100 })
      setItems(inv.items)
      setFehler('')
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
      setItems([])
    }
  }, [])

  useEffect(() => { void laden() }, [laden])

  return (
    <div data-testid="more-public-vorlagen">
      <h1 style={{ fontSize: 22, margin: '0 0 8px' }}>📦 Public Vorlagen-Gallery</h1>
      <p style={{ fontSize: 12, color: '#9aa0a6', marginBottom: 16 }}>
        Referenz-Architekturen, Docker-Compose-Stacks, Entscheidungstabellen und
        TOGAF-Bäume aus dem zentralen „Public Vorlagen“-Workspace —{' '}
        <b style={{ color: '#cfe0f7' }}>1-Klick-Kopie</b> in den eigenen Workspace
        (Deep-Clone inkl. Kanten, Sie werden Business-/IT-Owner, Audit-Task wird
        angelegt; danach öffnet sich Ihr AI Studio mit der Kopie).
      </p>
      {fehler && <div style={{ ...CARD, color: '#f87171' }}>Fehler: {fehler}</div>}
      {items === null && !fehler && (
        <div style={{ color: '#6b7280', fontSize: 13 }}>Lade Vorlagen…</div>
      )}
      {items !== null && publicWsId === null && (
        <div style={{ ...CARD, color: '#9aa0a6' }}>
          Kein Public Workspace auf diesem System vorhanden.
        </div>
      )}
      {items !== null && publicWsId !== null && items.filter(istVorlagenRoot).length === 0 && (
        <div style={{ ...CARD, color: '#9aa0a6' }}>
          Der Public Workspace enthält noch keine Vorlagen.
        </div>
      )}
      {items !== null && publicWsId !== null && items.filter(istVorlagenRoot).map((v) => (
        <div
          key={v.id}
          data-testid={`public-vorlage-${v.id}`}
          style={{ ...CARD, marginBottom: 10, display: 'flex', alignItems: 'center', gap: 12 }}
        >
          <div style={{ flex: 1, minWidth: 0 }}>
            <div style={{ fontSize: 14, fontWeight: 600, color: '#e8eaed' }}>
              {v.name}
            </div>
            <div style={{ fontSize: 11, color: '#6b7280', marginTop: 2 }}>
              {v.node_type}
              {v.status ? ` · ${v.status}` : ''}
            </div>
          </div>
          <PublicVorlagenKopierenButton
            compact
            nodeId={v.id}
            zielWsId={zielWsId}
            onKopiert={(r) => {
              if (r.ziel_wurzel_id) wechselZuZielWorkspace(String(zielWsId), r.ziel_wurzel_id)
            }}
          />
        </div>
      ))}
    </div>
  )
}

// ------------------------------------------------------------------ Todos-Seite

function TodosSeite() {
  const [todos, setTodos] = useState<MoreTodo[] | null>(null)
  const [fehler, setFehler] = useState('')
  const [statusFilter, setStatusFilter] = useState<string>('')

  const laden = useCallback(async () => {
    try {
      const r = await fetch(
        `/api/more/todos?workspace_id=${MORE_WS}${statusFilter ? `&status=${encodeURIComponent(statusFilter)}` : ''}`,
        { headers: { 'Content-Type': 'application/json', ...authHeader() } },
      )
      if (!r.ok) throw new Error(`${r.status}: ${await r.text()}`)
      setTodos(await r.json() as MoreTodo[])
      setFehler('')
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
      setTodos([])
    }
  }, [statusFilter])

  useEffect(() => { void laden() }, [laden])

  return (
    <div data-testid="more-todos">
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 18, flexWrap: 'wrap' }}>
        <h1 style={{ fontSize: 22, margin: 0 }}>✅ To-Dos &amp; Action Items</h1>
        <select
          data-testid="more-todos-status-filter"
          value={statusFilter}
          onChange={e => setStatusFilter(e.target.value)}
          style={{
            marginLeft: 'auto', background: '#14161a', color: '#e8eaed',
            border: '1px solid #3d5175', borderRadius: 6, padding: '5px 8px',
            fontSize: 12, fontFamily: 'system-ui, sans-serif',
          }}
        >
          <option value="">alle Status</option>
          <option value="offen">offen</option>
          <option value="in-arbeit">in-arbeit</option>
          <option value="erledigt">erledigt</option>
        </select>
      </div>
      <p style={{ fontSize: 12, color: '#9aa0a6', marginBottom: 16 }}>
        Automatisch generiert aus gebrochenen Quality Seals, Board-Auflagen,
        fehlenden Ownern und Drift-Alerts.
      </p>
      {fehler && (
        <div style={{ ...CARD, background: '#5f1d1d', borderColor: '#a33', color: '#fff' }}>
          Fehler: {fehler}
        </div>
      )}
      {todos === null && !fehler && (
        <div style={{ color: '#6b7280', fontSize: 13 }}>Lade To-Dos…</div>
      )}
      {todos !== null && todos.length === 0 && (
        <div style={{ color: '#6b7280', fontSize: 13 }}>Keine To-Dos{statusFilter ? ` mit Status '${statusFilter}'` : ''}.</div>
      )}
      {(todos ?? []).map(t => (
        <div key={t.id} data-testid={`more-todo-${t.id}`} style={CARD}>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
            <span
              style={{
                ...CHIP_BASE,
                color: PRIO_FARBE[t.prioritaet] ?? '#9aa0a6',
                borderColor: PRIO_FARBE[t.prioritaet] ?? '#9aa0a6',
              }}
            >{t.prioritaet}</span>
            <span style={{
              ...CHIP_BASE,
              color: TODO_STATUS_FARBE[t.status] ?? '#9aa0a6',
              borderColor: TODO_STATUS_FARBE[t.status] ?? '#9aa0a6',
            }}>{t.status}</span>
            <span style={CHIP_BASE}>{QUELLE_LABEL[t.quelle] ?? t.quelle}</span>
            <span style={{ ...CHIP_BASE, marginLeft: 'auto' }}>{t.erstellt}</span>
          </div>
          <div style={{ fontSize: 14, fontWeight: 600, marginTop: 6 }}>{t.titel}</div>
          {t.beschreibung && (
            <div style={{ fontSize: 12, color: '#9aa0a6', marginTop: 4 }}>{t.beschreibung}</div>
          )}
        </div>
      ))}
    </div>
  )
}

// ------------------------------------------------------------------ Decisions-Seite

function DecisionsSeite() {
  const [decisions, setDecisions] = useState<MoreDecision[] | null>(null)
  const [fehler, setFehler] = useState('')
  const [statusFilter, setStatusFilter] = useState<string>('')
  const [aufgeklappt, setAufgeklappt] = useState<Set<string>>(new Set())

  const laden = useCallback(async () => {
    try {
      const r = await fetch(
        `/api/more/decisions${statusFilter ? `?status=${encodeURIComponent(statusFilter)}` : ''}`,
        { headers: { 'Content-Type': 'application/json', ...authHeader() } },
      )
      if (!r.ok) throw new Error(`${r.status}: ${await r.text()}`)
      setDecisions(await r.json() as MoreDecision[])
      setFehler('')
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
      setDecisions([])
    }
  }, [statusFilter])

  useEffect(() => { void laden() }, [laden])

  const toggle = (id: string) => {
    setAufgeklappt(prev => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  return (
    <div data-testid="more-decisions">
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 18, flexWrap: 'wrap' }}>
        <h1 style={{ fontSize: 22, margin: 0 }}>⚖️ Architecture Decisions (ADR Register)</h1>
        <select
          data-testid="more-decisions-status-filter"
          value={statusFilter}
          onChange={e => setStatusFilter(e.target.value)}
          style={{
            marginLeft: 'auto', background: '#14161a', color: '#e8eaed',
            border: '1px solid #3d5175', borderRadius: 6, padding: '5px 8px',
            fontSize: 12, fontFamily: 'system-ui, sans-serif',
          }}
        >
          <option value="">alle Status</option>
          <option value="vorgeschlagen">vorgeschlagen</option>
          <option value="angenommen">angenommen</option>
          <option value="abgelehnt">abgelehnt</option>
          <option value="umgesetzt">umgesetzt</option>
        </select>
      </div>
      <p style={{ fontSize: 12, color: '#9aa0a6', marginBottom: 16 }}>
        Alle Architektur-Board-Entscheidungen mit Kontext, Entscheidung und Folgen.
      </p>
      {fehler && (
        <div style={{ ...CARD, background: '#5f1d1d', borderColor: '#a33', color: '#fff' }}>
          Fehler: {fehler}
        </div>
      )}
      {decisions === null && !fehler && (
        <div style={{ color: '#6b7280', fontSize: 13 }}>Lade ADRs…</div>
      )}
      {decisions !== null && decisions.length === 0 && (
        <div style={{ color: '#6b7280', fontSize: 13 }}>Keine ADRs{statusFilter ? ` mit Status '${statusFilter}'` : ''}.</div>
      )}
      {(decisions ?? []).map(d => {
        const offen = aufgeklappt.has(d.id)
        return (
          <div
            key={d.id}
            data-testid={`more-decision-${d.id}`}
            onClick={() => toggle(d.id)}
            style={{ ...CARD, cursor: 'pointer' }}
          >
            <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
              <span style={{
                ...CHIP_BASE,
                color: DECISION_STATUS_FARBE[d.status] ?? '#9aa0a6',
                borderColor: DECISION_STATUS_FARBE[d.status] ?? '#9aa0a6',
              }}>{d.status}</span>
              <span style={{ fontSize: 11, color: '#6b7280' }}>{d.id}</span>
              <span style={{ ...CHIP_BASE, marginLeft: 'auto' }}>{d.erstellt}</span>
              {(d.tags ?? []).map(tag => (
                <span key={tag} style={CHIP_BASE}>#{tag}</span>
              ))}
            </div>
            <div style={{ fontSize: 14, fontWeight: 600, marginTop: 6 }}>
              {offen ? '▼' : '▶'} {d.titel}
            </div>
            {offen && (
              <div style={{ marginTop: 10, paddingTop: 10, borderTop: '1px solid #2a2e35' }}>
                {d.kontext && (
                  <div style={{ marginBottom: 8 }}>
                    <div style={{ fontSize: 11, color: '#9aa0a6', textTransform: 'uppercase', marginBottom: 2 }}>Kontext</div>
                    <div style={{ fontSize: 12.5, lineHeight: 1.5 }}>{d.kontext}</div>
                  </div>
                )}
                {d.entscheidung && (
                  <div style={{ marginBottom: 8 }}>
                    <div style={{ fontSize: 11, color: '#9aa0a6', textTransform: 'uppercase', marginBottom: 2 }}>Entscheidung</div>
                    <div style={{ fontSize: 12.5, lineHeight: 1.5 }}>{d.entscheidung}</div>
                  </div>
                )}
                {d.folgen && (
                  <div>
                    <div style={{ fontSize: 11, color: '#9aa0a6', textTransform: 'uppercase', marginBottom: 2 }}>Folgen</div>
                    <div style={{ fontSize: 12.5, lineHeight: 1.5 }}>{d.folgen}</div>
                  </div>
                )}
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}

// Re-export für App.tsx
export { BTN_BACK }
