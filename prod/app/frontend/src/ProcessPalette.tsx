// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * ProcessPalette (v007 Phase 1, Konzept §4.2) — linke Werkzeugpalette des
 * Prozess-Editors. HTML5-Drag&Drop: die Elemente sind `draggable` und legen
 * ihren Knotentyp ins dataTransfer; ProcessEditor liest ihn beim Drop auf den
 * Canvas und erstellt an der Drop-Position einen neuen Graph-Knoten.
 */
import type { DragEvent } from 'react'
import type { ProcessNodeType } from './api'

/** Ein Palette-Eintrag: Typ + Icon + Label + Tooltip-Hinweis. */
export interface PaletteEintrag {
  type: ProcessNodeType
  icon: string
  label: string
  hinweis: string
}

/** Die 6 MVP-Knotentypen (Konzept §2/§4.1). */
export const PALETTE_ITEMS: PaletteEintrag[] = [
  { type: 'startEvent', icon: '○', label: 'Start-Event',
    hinweis: 'Startpunkt — genau 1 pro Prozess' },
  { type: 'endEvent', icon: '⬤', label: 'End-Event',
    hinweis: 'Endpunkt — mindestens 1 pro Prozess' },
  { type: 'userTask', icon: '▭', label: 'User-Task',
    hinweis: 'Manuelle Tätigkeit eines Users' },
  { type: 'serviceTask', icon: '⚙', label: 'Service-Task',
    hinweis: 'Automatisierter Service / Systemschritt' },
  { type: 'exclusiveGateway', icon: '◇', label: 'XOR-Gateway',
    hinweis: 'Exklusives ODER — genau ein Pfad' },
  { type: 'parallelGateway', icon: '✛', label: 'AND-Gateway',
    hinweis: 'Parallel-Fork/Join — alle Pfade' },
]

/** MIME-Typ des HTML5-DnD-Transfers (ProcessEditor liest ihn beim Drop). */
export const PROCESS_NODE_DND_MIME = 'application/julyve-process-node'

export default function ProcessPalette() {
  const onDragStart = (e: DragEvent<HTMLDivElement>, typ: ProcessNodeType) => {
    e.dataTransfer.setData(PROCESS_NODE_DND_MIME, typ)
    // Fallback für Browser, die Custom-MIME beim getData ignorieren:
    e.dataTransfer.setData('text/plain', typ)
    e.dataTransfer.effectAllowed = 'copy'
  }

  return (
    <aside
      data-testid="process-palette"
      style={{
        borderBottom: '1px solid #2a2e35',
        padding: '8px 8px 10px',
      }}
    >
      <div style={{
        fontSize: 10, color: '#6b7280', textTransform: 'uppercase',
        letterSpacing: 0.5, padding: '2px 4px 6px',
      }}>Elemente</div>
      {PALETTE_ITEMS.map(item => (
        <div
          key={item.type}
          draggable
          data-testid={`palette-${item.type}`}
          title={item.hinweis}
          onDragStart={e => onDragStart(e, item.type)}
          className="process-palette-item"
          style={{
            display: 'flex', alignItems: 'center', gap: 8, cursor: 'grab',
            padding: '6px 8px', borderRadius: 6, marginBottom: 2,
            border: '1px solid #2a2e35', background: '#1b1e25',
            color: '#e8eaed', fontSize: 12,
            fontFamily: 'system-ui, sans-serif',
            userSelect: 'none',
          }}
        >
          <span style={{
            width: 18, height: 18, display: 'inline-flex', alignItems: 'center',
            justifyContent: 'center', fontSize: 13, fontWeight: 700, color: '#4c8bf5',
          }}>{item.icon}</span>
          <span>{item.label}</span>
        </div>
      ))}
    </aside>
  )
}
