// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

// Visual editor for decision tables (type='entscheidungstabelle').
// Edits conditions, actions and rules; auto-saves via PATCH with 1s debounce.

import { useCallback, useEffect, useRef, useState } from 'react'
import type { CSSProperties } from 'react'
import { api, type Objekt } from './api'

interface Bedingung { name: string; werte: string[] }
interface Aktion { name: string; werte: string[] }
interface Regel {
  id: string
  bedingungen: Record<string, string>
  aktionen: Record<string, string>
}
interface ETData {
  bedingungen: Bedingung[]
  aktionen: Aktion[]
  regeln: Regel[]
  else_aktion?: Record<string, string>
}

// Normalizes raw data (accepts strings or {name, werte} entries).
function normalisieren(raw: unknown): ETData {
  const r = (raw ?? {}) as Record<string, unknown>
  const zuSpalte = (x: unknown): Bedingung =>
    typeof x === 'string'
      ? { name: x, werte: [] }
      : {
          name: String((x as Bedingung)?.name ?? ''),
          werte: Array.isArray((x as Bedingung)?.werte)
            ? (x as Bedingung).werte.map(String)
            : [],
        }
  const bedingungen = Array.isArray(r.bedingungen)
    ? (r.bedingungen as unknown[]).map(zuSpalte)
    : []
  const aktionen = Array.isArray(r.aktionen)
    ? (r.aktionen as unknown[]).map(zuSpalte)
    : []
  const regeln: Regel[] = Array.isArray(r.regeln)
    ? (r.regeln as unknown[]).map((e, i) => {
        const o = (e ?? {}) as Record<string, unknown>
        const akt = o.aktionen
        return {
          id: String(o.id ?? `R${i + 1}`),
          bedingungen:
            typeof o.bedingungen === 'object' && o.bedingungen !== null
              ? Object.fromEntries(
                  Object.entries(o.bedingungen as Record<string, unknown>).map(
                    ([k, v]) => [k, String(v)],
                  ),
                )
              : {},
          aktionen:
            typeof akt === 'object' && akt !== null
              ? Object.fromEntries(
                  Object.entries(akt as Record<string, unknown>).map(([k, v]) => [
                    k,
                    String(v),
                  ]),
                )
              : akt != null
                ? { ergebnis: String(akt) }
                : {},
        }
      })
    : []
  const else_aktion =
    typeof r.else_aktion === 'object' && r.else_aktion !== null
      ? Object.fromEntries(
          Object.entries(r.else_aktion as Record<string, unknown>).map(([k, v]) => [
            k,
            String(v),
          ]),
        )
      : undefined
  return { bedingungen, aktionen, regeln, else_aktion }
}

interface Props {
  objekt: Objekt
  aktualisiert: () => void
}

export default function EntscheidungstabelleEditor({ objekt, aktualisiert }: Props) {
  const [data, setData] = useState<ETData>(() => normalisieren(objekt.data))
  const [speicherStatus, setSpeicherStatus] = useState<'sauber' | 'offen' | 'sichert' | 'fehler'>(
    'sauber',
  )
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const zuletztGespeichert = useRef<string>(JSON.stringify(normalisieren(objekt.data)))

  // Reset when a different object is selected.
  useEffect(() => {
    const n = normalisieren(objekt.data)
    setData(n)
    zuletztGespeichert.current = JSON.stringify(n)
    setSpeicherStatus('sauber')
  }, [objekt.id]) // eslint-disable-line react-hooks/exhaustive-deps

  // External updates (e.g. after KI-Verfeinerung).
  useEffect(() => {
    const n = normalisieren(objekt.data)
    const key = JSON.stringify(n)
    if (key !== zuletztGespeichert.current && key !== JSON.stringify(data)) {
      setData(n)
      zuletztGespeichert.current = key
      setSpeicherStatus('sauber')
    }
  }, [objekt.data]) // eslint-disable-line react-hooks/exhaustive-deps

  const speichern = useCallback(
    async (neu: ETData) => {
      setSpeicherStatus('sichert')
      try {
        await api.update(objekt.id, { data: neu as unknown as Record<string, unknown> })
        zuletztGespeichert.current = JSON.stringify(neu)
        setSpeicherStatus('sauber')
        aktualisiert()
      } catch {
        setSpeicherStatus('fehler')
      }
    },
    [objekt.id, aktualisiert],
  )

  const aendern = useCallback(
    (fn: (d: ETData) => ETData) => {
      setData(alt => {
        const neu = fn(alt)
        if (timer.current) clearTimeout(timer.current)
        setSpeicherStatus('offen')
        timer.current = setTimeout(() => void speichern(neu), 1000)
        return neu
      })
    },
    [speichern],
  )

  useEffect(() => () => { if (timer.current) clearTimeout(timer.current) }, [])

  // ---- Mutatoren -----------------------------------------------------------
  const setZelle = (idx: number, art: 'bedingungen' | 'aktionen', spalte: string, wert: string) =>
    aendern(d => ({
      ...d,
      regeln: d.regeln.map((r, i) =>
        i === idx ? { ...r, [art]: { ...r[art], [spalte]: wert } } : r,
      ),
    }))

  const regelHinzu = () =>
    aendern(d => ({
      ...d,
      regeln: [
        ...d.regeln,
        { id: `R${d.regeln.length + 1}`, bedingungen: {}, aktionen: {} },
      ],
    }))

  const regelLoeschen = (idx: number) =>
    aendern(d => ({ ...d, regeln: d.regeln.filter((_, i) => i !== idx) }))

  const bedingungHinzu = () =>
    aendern(d => ({
      ...d,
      bedingungen: [...d.bedingungen, { name: `bedingung_${d.bedingungen.length + 1}`, werte: [] }],
    }))

  const aktionHinzu = () =>
    aendern(d => ({
      ...d,
      aktionen: [...d.aktionen, { name: `aktion_${d.aktionen.length + 1}`, werte: [] }],
    }))

  const spalteUmbenennen = (
    art: 'bedingungen' | 'aktionen',
    idx: number,
    neu: string,
  ) =>
    aendern(d => {
      const alt = d[art][idx].name
      if (!neu || neu === alt) return d
      const spalten = d[art].map((s, i) => (i === idx ? { ...s, name: neu } : s))
      const regeln = d.regeln.map(r => {
        const eintraege = Object.entries(r[art]).map(([k, v]) => [k === alt ? neu : k, v] as const)
        return { ...r, [art]: Object.fromEntries(eintraege) }
      })
      const else_aktion =
        art === 'aktionen' && d.else_aktion
          ? Object.fromEntries(
              Object.entries(d.else_aktion).map(([k, v]) => [k === alt ? neu : k, v]),
            )
          : d.else_aktion
      return { ...d, [art]: spalten, regeln, else_aktion }
    })

  const spalteLoeschen = (art: 'bedingungen' | 'aktionen', idx: number) =>
    aendern(d => {
      const name = d[art][idx].name
      const regeln = d.regeln.map(r => {
        const kopie = { ...r[art] }
        delete kopie[name]
        return { ...r, [art]: kopie }
      })
      const else_aktion = { ...(d.else_aktion ?? {}) }
      if (art === 'aktionen') delete else_aktion[name]
      return {
        ...d,
        [art]: d[art].filter((_, i) => i !== idx),
        regeln,
        else_aktion: Object.keys(else_aktion).length ? else_aktion : undefined,
      }
    })

  const werteSetzen = (art: 'bedingungen' | 'aktionen', idx: number, text: string) =>
    aendern(d => ({
      ...d,
      [art]: d[art].map((s, i) =>
        i === idx
          ? { ...s, werte: text.split(',').map(w => w.trim()).filter(Boolean) }
          : s,
      ),
    }))

  // ---- Validierung ----------------------------------------------------------
  const zelleUngueltig = (
    art: 'bedingungen' | 'aktionen',
    spalte: string,
    wert: string | undefined,
  ): boolean => {
    if (wert === undefined || wert === '') return true
    if (art === 'aktionen') {
      const def = data.aktionen.find(a => a.name === spalte)
      if (def && def.werte.length > 0) return !def.werte.includes(wert)
    }
    return false
  }

  // ---- Styles ---------------------------------------------------------------
  const inputStyle: CSSProperties = {
    width: '100%', background: 'transparent', color: '#e8eaed',
    border: 'none', outline: 'none', fontSize: 12, padding: '4px 6px',
    fontFamily: 'inherit',
  }
  const zellenStyle = (ungueltig: boolean): CSSProperties => ({
    border: '1px solid #2a2e35',
    background: ungueltig ? 'rgba(248,113,113,0.12)' : '#1e2128',
    outline: ungueltig ? '1px solid rgba(248,113,113,0.45)' : 'none',
    minWidth: 80,
  })
  const kopfInputStyle: CSSProperties = {
    ...inputStyle, fontWeight: 600, color: '#9ec2fa',
  }
  const kleinBtn: CSSProperties = {
    background: 'transparent', color: '#9aa0a6', border: 'none',
    cursor: 'pointer', fontSize: 12, padding: '2px 4px',
  }

  const SpaltenKopf = ({ art, idx }: { art: 'bedingungen' | 'aktionen'; idx: number }) => {
    const s = data[art][idx]
    return (
      <th style={{ border: '1px solid #2a2e35', background: '#17191e', padding: 2, verticalAlign: 'top' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 2 }}>
          <input
            value={s.name}
            onChange={e =>
              setData(d => ({
                ...d,
                [art]: d[art].map((x, i) => (i === idx ? { ...x, name: e.target.value } : x)),
              }))
            }
            onBlur={e => spalteUmbenennen(art, idx, e.target.value.trim())}
            style={kopfInputStyle}
            title="Spaltenname (Enter/Blur übernimmt Umbenennung)"
          />
          <button onClick={() => spalteLoeschen(art, idx)} style={kleinBtn} title="Spalte löschen">✕</button>
        </div>
        <input
          value={s.werte.join(', ')}
          placeholder="Werte: a, b, c"
          onChange={e => werteSetzen(art, idx, e.target.value)}
          style={{ ...inputStyle, fontSize: 10, color: '#6b7280' }}
          title="Erlaubte Werte (Komma-getrennt)"
        />
      </th>
    )
  }

  return (
    <div style={{ fontSize: 12 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 }}>
        <span style={{ fontWeight: 600 }}>Entscheidungstabelle</span>
        <span style={{ fontSize: 11, color: '#6b7280' }}>
          {speicherStatus === 'offen' && '● Änderungen ausstehend…'}
          {speicherStatus === 'sichert' && '💾 Speichern…'}
          {speicherStatus === 'sauber' && '✓ Gespeichert'}
          {speicherStatus === 'fehler' && '⚠️ Fehler beim Speichern'}
        </span>
        {(() => {
          // Deterministische ET-Validierung (Argon Tipp 2): Badge, wenn der
          // Backend-Validator warnings hinterlegt hat.
          const vw = (objekt.data?.validation_warnings as unknown)
          const liste = Array.isArray(vw) ? (vw as string[]) : []
          if (liste.length === 0) return null
          const hatKritisch = liste.some(w =>
            /Widerspruch|fehlend/i.test(w))
          const farbe = hatKritisch ? '#ef4444' : '#eab308'
          const bg = hatKritisch
            ? 'rgba(239,68,68,.12)' : 'rgba(234,179,8,.12)'
          return (
            <span
              title={liste.join('\n')}
              data-testid="et-validation-warnings-badge"
              style={{
                marginLeft: 'auto', padding: '3px 8px', borderRadius: 6,
                background: bg, color: farbe, border: `1px solid ${farbe}`,
                fontSize: 11, fontWeight: 600, cursor: 'help',
                whiteSpace: 'nowrap',
              }}
            >
              ⚠ {liste.length} Warnung{liste.length === 1 ? '' : 'en'}
            </span>
          )
        })()}
      </div>

      <div style={{ overflowX: 'auto' }}>
        <table style={{ borderCollapse: 'collapse', width: '100%' }}>
          <thead>
            <tr>
              <th style={{ border: '1px solid #2a2e35', background: '#17191e', padding: 4, fontSize: 10, color: '#6b7280' }}>#</th>
              {data.bedingungen.map((_, i) => (
                <SpaltenKopf key={`b${i}`} art="bedingungen" idx={i} />
              ))}
              {data.aktionen.map((_, i) => (
                <SpaltenKopf key={`a${i}`} art="aktionen" idx={i} />
              ))}
              <th style={{ border: '1px solid #2a2e35', background: '#17191e', width: 30 }} />
            </tr>
            <tr>
              <th style={{ border: '1px solid #2a2e35', background: '#111318', fontSize: 10, color: '#6b7280', padding: 2 }}>
                <button onClick={bedingungHinzu} style={kleinBtn} title="Bedingungsspalte hinzufügen">+B</button>
              </th>
              {data.bedingungen.map((_, i) => (
                <th key={`bb${i}`} style={{ border: '1px solid #2a2e35', background: '#111318', fontSize: 10, color: '#6b7280', padding: 2 }}>
                  Bedingung
                </th>
              ))}
              {data.aktionen.map((_, i) => (
                <th key={`ab${i}`} style={{ border: '1px solid #2a2e35', background: '#111318', fontSize: 10, color: '#6b7280', padding: 2 }}>
                  Aktion
                </th>
              ))}
              <th style={{ border: '1px solid #2a2e35', background: '#111318', padding: 2 }}>
                <button onClick={aktionHinzu} style={kleinBtn} title="Aktionsspalte hinzufügen">+A</button>
              </th>
            </tr>
          </thead>
          <tbody>
            {data.regeln.map((regel, ri) => (
              <tr key={ri}>
                <td style={{ border: '1px solid #2a2e35', background: '#1e2128', padding: '2px 6px', fontSize: 10, color: '#6b7280' }}>
                  {regel.id}
                </td>
                {data.bedingungen.map(b => (
                  <td key={`b${b.name}`} style={zellenStyle(zelleUngueltig('bedingungen', b.name, regel.bedingungen[b.name]))}>
                    <input
                      value={regel.bedingungen[b.name] ?? ''}
                      onChange={e => setZelle(ri, 'bedingungen', b.name, e.target.value)}
                      style={inputStyle}
                    />
                  </td>
                ))}
                {data.aktionen.map(a => {
                  const wert = regel.aktionen[a.name] ?? ''
                  const ungueltig = zelleUngueltig('aktionen', a.name, wert)
                  return (
                    <td key={`a${a.name}`} style={zellenStyle(ungueltig)}>
                      {a.werte.length > 0 ? (
                        <select
                          value={wert}
                          onChange={e => setZelle(ri, 'aktionen', a.name, e.target.value)}
                          style={{ ...inputStyle, background: 'transparent', fontFamily: 'inherit' }}
                        >
                          <option value="">—</option>
                          {a.werte.map(w => <option key={w} value={w}>{w}</option>)}
                          {wert && !a.werte.includes(wert) && (
                            <option value={wert}>{wert} (ungültig)</option>
                          )}
                        </select>
                      ) : (
                        <input
                          value={wert}
                          onChange={e => setZelle(ri, 'aktionen', a.name, e.target.value)}
                          style={inputStyle}
                        />
                      )}
                    </td>
                  )
                })}
                <td style={{ border: '1px solid #2a2e35', background: '#1e2128', textAlign: 'center' }}>
                  <button onClick={() => regelLoeschen(ri)} style={kleinBtn} title="Regel löschen">🗑</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <button
        onClick={regelHinzu}
        style={{
          marginTop: 8, background: '#2a3b52', color: '#e8eaed',
          border: '1px solid #3d5175', borderRadius: 6,
          padding: '5px 10px', fontSize: 12, cursor: 'pointer',
        }}
      >
        + Regel hinzufügen
      </button>

      <div style={{ fontSize: 10, color: '#6b7280', marginTop: 8 }}>
        Leere Zellen und ungültige Aktionswerte werden rot markiert. Änderungen werden 1s nach der letzten Eingabe gespeichert.
      </div>
    </div>
  )
}
