// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

// Auto-Zusammenfassung für Entscheidungstabellen im Tab "Beschreibung".
//
// Zweck (§3.5): Eine Entscheidungstabelle lebt von ihren Regeln — im
// Beschreibungs-Tab sieht man sonst nur den Fließtext. Diese Komponente liest
// die vorhandenen `data`-Formate und zeigt Kopfzeile + Regel-Vorschau.
// Das Tab "Daten (JSON)" bleibt unverändert der Ort zum BEARBEITEN.
//
// Untertützt beide Daten-Formate aus den Beständen:
//  - row-based:   {bedingungen:[{name,werte}], aktionen:[{name,werte}],
//                  regeln:[{id,bedingungen:{},aktionen:{}}], else_aktion:{}}
//  - columnar:    {bedingungen:[{name,spalten:[...]}],
//                  aktionen:[{name,spalten:[...]}], sonstige_regel:{}}
//    (je Spaltenindex eine Regel; "*" = "egal"/don't care)
//  - flache Regeln: ein Regel-Dict ohne bedingungen/aktionen — die Schlüssel
//    werden über die Spaltennamen auf Bedingungen und Aktionen verteilt.

import type { Objekt } from './api'

/** Kopfzeile + Vorschau-Zeilen einer Entscheidungstabelle. */
export interface ETZusammenfassung {
  /** true = keine Regeln vorhanden (data leer oder unvollständig). */
  leer: boolean
  /** "📋 Entscheidungstabelle: 3 Regeln, 2 Bedingungen, 1 Aktion, Else: ja". */
  kopf: string
  /** Vorschau der ersten MAX_VORSCHAU Regeln ("R1: wenn x → y"). */
  regeln: string[]
  /** Anzahl der nicht mehr gezeigten Regeln ("... N weitere"). */
  weitere: number
  anzahlBedingungen: number
  anzahlAktionen: number
}

/** So viele Regeln zeigt die Vorschau (Rest wird gezählt). */
export const MAX_VORSCHAU = 5

/** Ein Wert in einer Zelle — gekürzt, damit die Vorschau lesbar bleibt. */
function wertText(wert: unknown, maxLaenge = 40): string {
  if (wert === null || wert === undefined || wert === '') return ''
  let text: string
  if (Array.isArray(wert)) text = wert.map(w => wertText(w, maxLaenge)).join('/')
  else if (typeof wert === 'object') {
    text = Object.entries(wert as Record<string, unknown>)
      .map(([k, v]) => `${k}=${wertText(v, maxLaenge)}`)
      .join('/')
  } else text = String(wert)
  return text.length > maxLaenge ? `${text.slice(0, maxLaenge - 1)}…` : text
}

/** Spalten-Definitionen (Bedingungen oder Aktionen) auf Namen reduzieren. */
function spaltenNamen(roh: unknown): string[] {
  if (!Array.isArray(roh)) return []
  return roh
    .map(s => {
      if (typeof s === 'string') return s.trim()
      if (s && typeof s === 'object') {
        const o = s as Record<string, unknown>
        return String(o.name ?? o.text ?? o.id ?? '').trim()
      }
      return ''
    })
    .filter(Boolean)
}

/** Einen Zellen-Wert als "egal" erkennen (leer oder "*"). */
function istEgal(wert: unknown): boolean {
  return wert === undefined || wert === null || wert === '' || wert === '*'
}

/** "name=wert, name=wert" — "egal"-Zellen fallen weg. */
function zellenText(zellen: Record<string, unknown>): string {
  const teile = Object.entries(zellen)
    .filter(([, v]) => !istEgal(v))
    .map(([k, v]) => `${k}=${wertText(v)}`)
    .filter(t => !t.endsWith('='))
  return teile.join(', ')
}

/**
 * Regeln aus den Rohdaten ableiten — für BEIDE Bestands-Formate.
 * Rückgabe je Regel: {id, bedingungen, aktionen}.
 */
function regelnLesen(
  d: Record<string, unknown>,
  bedingungsNamen: string[],
  aktionsNamen: string[],
): { id: string; bedingungen: Record<string, unknown>; aktionen: Record<string, unknown> }[] {
  const roh = d.regeln
  if (Array.isArray(roh) && roh.length) {
    return roh.map((e, i) => {
      const o = (e ?? {}) as Record<string, unknown>
      const id = String(o.id ?? `R${i + 1}`)
      const b = o.bedingungen
      const a = o.aktionen
      if (b === undefined && a === undefined) {
        // Flache Regel: Schlüssel über die Spaltennamen verteilen.
        const bedingungen: Record<string, unknown> = {}
        const aktionen: Record<string, unknown> = {}
        Object.entries(o).forEach(([k, v]) => {
          if (k === 'id') return
          if (bedingungsNamen.includes(k)) bedingungen[k] = v
          else aktionen[k] = v
        })
        return { id, bedingungen, aktionen }
      }
      return {
        id,
        bedingungen:
          typeof b === 'object' && b !== null ? (b as Record<string, unknown>) : {},
        aktionen:
          typeof a === 'object' && a !== null
            ? (a as Record<string, unknown>)
            : a !== undefined && a !== null
              ? { ergebnis: a }
              : {},
      }
    })
  }
  // Columnar: je Spaltenindex eine Regel ("*" = egal).
  const spalten = (art: string): unknown[][] => {
    const liste = d[art]
    if (!Array.isArray(liste)) return []
    return liste.map(s =>
      s && typeof s === 'object' && Array.isArray((s as Record<string, unknown>).spalten)
        ? ((s as Record<string, unknown>).spalten as unknown[])
        : [],
    )
  }
  const bSpalten = spalten('bedingungen')
  const aSpalten = spalten('aktionen')
  const anzahl = Math.max(0, ...bSpalten.map(s => s.length), ...aSpalten.map(s => s.length))
  const regeln: {
    id: string
    bedingungen: Record<string, unknown>
    aktionen: Record<string, unknown>
  }[] = []
  for (let i = 0; i < anzahl; i++) {
    const bedingungen: Record<string, unknown> = {}
    const aktionen: Record<string, unknown> = {}
    bSpalten.forEach((s, si) => {
      if (bedingungsNamen[si] && !istEgal(s[i])) bedingungen[bedingungsNamen[si]] = s[i]
    })
    aSpalten.forEach((s, si) => {
      if (aktionsNamen[si] && !istEgal(s[i])) aktionen[aktionsNamen[si]] = s[i]
    })
    regeln.push({ id: `R${i + 1}`, bedingungen, aktionen })
  }
  return regeln
}

/** Zusammenfassung aus `objekt.data` bauen (rein, ohne React). */
export function etZusammenfassung(data: unknown): ETZusammenfassung {
  const d = (data ?? {}) as Record<string, unknown>
  const bedingungsNamen = spaltenNamen(d.bedingungen)
  const aktionsNamen = spaltenNamen(d.aktionen)
  const regeln = regelnLesen(d, bedingungsNamen, aktionsNamen)

  const elseRoh = d.else_aktion ?? d.sonstige_regel
  const hatElse =
    !!elseRoh &&
    typeof elseRoh === 'object' &&
    Object.keys(elseRoh as Record<string, unknown>).length > 0

  if (regeln.length === 0) {
    return {
      leer: true,
      kopf: '⚠️ Keine Regeln — Daten leer',
      regeln: [],
      weitere: 0,
      anzahlBedingungen: bedingungsNamen.length,
      anzahlAktionen: aktionsNamen.length,
    }
  }

  const vorschau = regeln.slice(0, MAX_VORSCHAU).map(r => {
    const wenn = zellenText(r.bedingungen) || 'immer'
    const dann = zellenText(r.aktionen) || '—'
    return `${r.id}: wenn ${wenn} → ${dann}`
  })

  return {
    leer: false,
    kopf:
      `📋 Entscheidungstabelle: ${regeln.length} Regel` +
      `${regeln.length === 1 ? '' : 'n'}, ${bedingungsNamen.length} Bedingung` +
      `${bedingungsNamen.length === 1 ? '' : 'en'}, ${aktionsNamen.length} Aktion` +
      `${aktionsNamen.length === 1 ? '' : 'en'}, Else: ${hatElse ? 'ja' : 'nein'}`,
    regeln: vorschau,
    weitere: Math.max(0, regeln.length - MAX_VORSCHAU),
    anzahlBedingungen: bedingungsNamen.length,
    anzahlAktionen: aktionsNamen.length,
  }
}

export default function EntscheidungstabelleZusammenfassung({ objekt }: { objekt: Objekt }) {
  const z = etZusammenfassung(objekt.data)

  if (z.leer) {
    return (
      <div
        data-testid="et-zusammenfassung"
        data-leer="true"
        style={{
          marginTop: 12, background: 'rgba(248,113,113,0.08)',
          border: '1px solid rgba(248,113,113,0.35)', borderRadius: 6,
          padding: '8px 10px', fontSize: 12, color: '#fca5a5',
        }}
      >
        <span data-testid="et-zusammenfassung-leer">{z.kopf}</span>
        <div style={{ fontSize: 11, color: '#9aa0a6', marginTop: 4 }}>
          Regeln im Tab „Daten (JSON)“ oder über „↓ Verfeinern“ erzeugen lassen.
        </div>
      </div>
    )
  }

  return (
    <div
      data-testid="et-zusammenfassung"
      data-leer="false"
      style={{
        marginTop: 12, background: '#1e2128', border: '1px solid #2a2e35',
        borderRadius: 6, padding: '8px 10px',
      }}
    >
      <div
        data-testid="et-zusammenfassung-kopf"
        style={{ fontSize: 12, fontWeight: 600, color: '#9ec2fa', marginBottom: 6 }}
      >{z.kopf}</div>
      {z.regeln.map((zeile, i) => (
        <div
          key={i}
          data-testid={`et-regel-${i}`}
          style={{
            fontSize: 11.5, color: '#c7d0dd', marginBottom: 2,
            fontFamily: 'ui-monospace, Consolas, monospace',
            overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
          }}
          title={zeile}
        >{zeile}</div>
      ))}
      {z.weitere > 0 && (
        <div
          data-testid="et-regel-weitere"
          style={{ fontSize: 11, color: '#6b7280', marginTop: 4 }}
        >… {z.weitere} weitere</div>
      )}
    </div>
  )
}
