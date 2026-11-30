// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

import { api, istStale, staleGrund, istDeployt, deployPort, deployHealth, prozessEbeneVon, TYP_ICON, TYP_LABEL, type BaumNode, type ObjektTyp } from './api'

interface Props {
  wurzeln: BaumNode[]
  aufgeklappt: Set<string>
  toggle: (id: string) => void
  auswahl: string | null
  waehlen: (id: string) => void
  mutiert: () => void
  /** Kind-Objekt hinzufügen — App.tsx öffnet den KindObjektDialog. */
  onKind?: (parentId: string) => void
  /** Mobile: größere Zeilen und Touch-Targets (min. 36px) für Finger-Bedienung. */
  mobile?: boolean
}

// Aufklappbarer Hierarchie-Baum (Konzept §12.1/12.2 — analog Datei-Explorer)
export default function BaumBaum({ wurzeln, aufgeklappt, toggle, auswahl, waehlen, mutiert, onKind, mobile = false }: Props) {
  const loeschen = async (e: React.MouseEvent, id: string) => {
    e.stopPropagation()
    if (!confirm('Objekt inkl. aller Kind-Objekte löschen?')) return
    await api.loeschen(id)
    mutiert()
  }

  const kindHinzufuegen = async (e: React.MouseEvent, parent: BaumNode) => {
    e.stopPropagation()
    // Wenn App.tsx einen onKind-Callback bereitstellt, wird der
    // KindObjektDialog (echter Modal) geöffnet statt window.prompt().
    if (onKind) {
      onKind(parent.id)
      return
    }
    // Fallback: Inline-Erstellung ohne Dialog (sollte nicht vorkommen,
    // da App.tsx onKind immer setzt).
    try {
      const neu = await api.neu({ type: 'attribut' as ObjektTyp, title: 'Neues Objekt', parent: parent.id })
      mutiert()
      void neu
    } catch (err) {
      alert(`Fehler: ${err instanceof Error ? err.message : err}`)
    }
  }

  const zeile = (n: BaumNode, tiefe: number): React.ReactNode => {
    const offen = aufgeklappt.has(n.id)
    const kinder = n.children ?? []
    const hatKinder = kinder.length > 0
    // Varianten-Markierung aus der KI-Verfeinerung: recommended true/false
    const recommended = (n.data as Record<string, unknown> | undefined)?.recommended
    const istNichtEmpfohlen = recommended === false
    const istEmpfohlen = recommended === true
    // Touch-Targets: auf Mobile 36x36, auf Desktop kompakt wie bisher
    const knopfGroesse = mobile ? 36 : 20
    const iconGroesse = mobile ? 16 : 14
    return (
      <div key={n.id}>
        <div
          className="baum-zeile"
          onClick={() => waehlen(n.id)}
          style={{
            display: 'flex', alignItems: 'center', gap: 4,
            padding: mobile ? '8px 4px' : '3px 4px',
            paddingLeft: 4 + tiefe * (mobile ? 12 : 14),
            minHeight: mobile ? 44 : undefined,
            borderRadius: 4, cursor: 'pointer', fontSize: mobile ? 15 : 13,
            background: auswahl === n.id ? '#2a3b52' : 'transparent',
            opacity: istNichtEmpfohlen ? 0.5 : 1,
          }}
          onMouseEnter={e => { if (auswahl !== n.id) e.currentTarget.style.background = '#23262c' }}
          onMouseLeave={e => { if (auswahl !== n.id) e.currentTarget.style.background = 'transparent' }}
        >
          {/* Aufklapp-Pfeil: Klick klappt auf/zu — unabhängig von Auswahl */}
          <span
            onClick={e => { e.stopPropagation(); toggle(n.id) }}
            style={{
              width: mobile ? 28 : 16, textAlign: 'center',
              cursor: hatKinder ? 'pointer' : 'default',
              opacity: hatKinder ? 1 : 0.25,
            }}
          >
            {hatKinder ? (offen ? '▼' : '▶') : '·'}
          </span>
          <span title={TYP_LABEL[n.type]}>{TYP_ICON[n.type]}</span>
          {/* §18.13: P-Badge mit Prozess-Stufe — am Limit mit Hand-out-Hinweis */}
          {(() => {
            const pe = prozessEbeneVon(n)
            if (!pe) return null
            const amLimit = pe.ebene >= pe.max
            return (
              <span
                title={amLimit
                  ? `Prozess-Ebene ${pe.ebene}/${pe.max} (Maximum) — nächste Verfeinerung → Implementierung (Modul/Code/ET/Datenmodell)`
                  : `Prozess-Ebene ${pe.ebene}/${pe.max}`}
                style={{
                  fontSize: 9, color: amLimit ? '#fbbf24' : '#7ea6d9',
                  border: `1px solid ${amLimit ? '#fbbf24' : '#3d5175'}`,
                  borderRadius: 3, padding: '0 3px', whiteSpace: 'nowrap',
                }}
              >P{pe.ebene}</span>
            )
          })()}
          <span style={{ flex: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
            {n.title}
            {istEmpfohlen && (
              <span style={{ color: '#fbbf24', fontSize: 10 }} title="KI-Empfehlung"> ★</span>
            )}
            {/* Stale-Badge (§18.14.2): abhängige Implementierung veraltet. */}
            {istStale(n) && (
              <span
                data-testid={`baum-stale-${n.id}`}
                title={staleGrund(n) || 'Abhängigkeit geändert — neu generieren'}
                style={{ color: '#fbbf24', fontSize: 11, marginLeft: 4 }}
              >⚠️</span>
            )}
            {/* Deployed-Badge (§18.15): laufender Container aus dem Execution Layer. */}
            {istDeployt(n) && (
              <span
                data-testid={`baum-deployed-${n.id}`}
                title={`Deployed über Hermes Desktop${deployPort(n) ? ` auf :${deployPort(n)}` : ''}${deployHealth(n) ? ` (${deployHealth(n)})` : ''}`}
                style={{ color: '#22c55e', fontSize: 11, marginLeft: 4 }}
              >📦</span>
            )}
          </span>
          <span
            title="Kind-Objekt hinzufügen"
            onClick={e => void kindHinzufuegen(e, n)}
            style={{
              opacity: mobile ? 1 : 0.7, fontSize: iconGroesse, padding: '0 4px',
              display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
              width: knopfGroesse, height: knopfGroesse, borderRadius: 4, cursor: 'pointer',
            }}
            onMouseEnter={e => { e.currentTarget.style.background = '#2a3b52' }}
            onMouseLeave={e => { e.currentTarget.style.background = 'transparent' }}
          >＋</span>
          <span
            title="Objekt löschen (inkl. Kinder)"
            onClick={e => void loeschen(e, n.id)}
            style={{
              opacity: mobile ? 0.75 : 0.45, fontSize: mobile ? 15 : 12, padding: '0 2px',
              display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
              width: knopfGroesse, height: knopfGroesse, borderRadius: 4, cursor: 'pointer',
            }}
          >🗑</span>
        </div>
        {offen && hatKinder && kinder.map(k => zeile(k, tiefe + 1))}
      </div>
    )
  }

  return <div>{wurzeln.map(w => zeile(w, 0))}</div>
}