// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

import { useEffect, useState } from 'react'
import { api, TYP_ICON, TYP_LABEL, type Objekt, type ObjektTyp } from './api'

interface Props {
  parentId: string
  onErstellt: (objekt: Objekt) => void
  onAbbruch: () => void
}

// Modal: Neues Kind-Objekt unter einem bestehenden Objekt anlegen.
// Erlaubte Typen werden basierend auf VERFEINERUNG_ZIELE des Eltern-Typs gefiltert.
export default function KindObjektDialog({ parentId, onErstellt, onAbbruch }: Props) {
  const [parent, setParent] = useState<Objekt | null>(null)
  const [titel, setTitel] = useState('')
  const [typ, setTyp] = useState<ObjektTyp>('attribut')
  const [beschreibung, setBeschreibung] = useState('')
  const [busy, setBusy] = useState(false)
  const [fehler, setFehler] = useState('')
  const [ziele, setZiele] = useState<ObjektTyp[]>([])

  useEffect(() => {
    void api.objekt(parentId).then(p => {
      setParent(p)
      // Erlaubte Kind-Typen aus VERFEINERUNG_ZIELE laden
      void api.typen().then(t => {
        const erlaubt = (t.verfeinerung_ziele[p.type] ?? ['attribut']) as ObjektTyp[]
        setZiele(erlaubt)
        setTyp(erlaubt[0])
      }).catch(() => {
        setZiele(['attribut'])
        setTyp('attribut')
      })
    }).catch(e => setFehler(`Eltern-Objekt konnte nicht geladen werden: ${e instanceof Error ? e.message : e}`))
  }, [parentId])

  const erstellen = async () => {
    if (!titel.trim()) {
      setFehler('Titel ist ein Pflichtfeld')
      return
    }
    setBusy(true)
    setFehler('')
    try {
      const neu = await api.neu({
        type: typ,
        title: titel.trim(),
        parent: parentId,
        beschreibung: beschreibung.trim(),
      })
      onErstellt(neu)
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
      setBusy(false)
    }
  }

  const inputStyle: React.CSSProperties = {
    width: '100%', background: '#14161a', color: '#e8eaed',
    border: '1px solid #2a2e35', borderRadius: 6, padding: '8px 10px',
    fontSize: 14, fontFamily: 'system-ui, sans-serif', outline: 'none',
  }

  return (
    <div
      onClick={() => { if (!busy) onAbbruch() }}
      style={{
        position: 'fixed', inset: 0, background: 'rgba(0,0,0,.6)',
        display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 200,
      }}
    >
      <div
        onClick={e => e.stopPropagation()}
        style={{
          background: '#1e2128', borderRadius: 10, padding: 24,
          width: 480, maxWidth: '90vw', border: '1px solid #2a2e35',
          fontFamily: 'system-ui, sans-serif',
        }}
      >
        <h3 style={{ margin: '0 0 4px', fontSize: 17 }}>
          ➕ Kind-Objekt hinzufügen
        </h3>
        <div style={{ fontSize: 12, color: '#9aa0a6', marginBottom: 16 }}>
          Unter: {parent ? `${TYP_ICON[parent.type]} ${parent.title}` : parentId}
        </div>

        <label style={{ display: 'block', marginBottom: 12 }}>
          <span style={{ fontSize: 12, color: '#9aa0a6', display: 'block', marginBottom: 4 }}>
            Titel *
          </span>
          <input
            autoFocus
            value={titel}
            onChange={e => setTitel(e.target.value)}
            onKeyDown={e => { if (e.key === 'Enter' && !busy) void erstellen() }}
            placeholder="z.B. Docker-Setup"
            style={inputStyle}
          />
        </label>

        <label style={{ display: 'block', marginBottom: 12 }}>
          <span style={{ fontSize: 12, color: '#9aa0a6', display: 'block', marginBottom: 4 }}>
            Typ *
          </span>
          <select
            value={typ}
            onChange={e => setTyp(e.target.value as ObjektTyp)}
            style={{ ...inputStyle, cursor: 'pointer' }}
          >
            {(ziele.length ? ziele : ['attribut' as ObjektTyp]).map(t => (
              <option key={t} value={t}>{TYP_ICON[t]} {t} — {TYP_LABEL[t]}</option>
            ))}
          </select>
        </label>

        <label style={{ display: 'block', marginBottom: 16 }}>
          <span style={{ fontSize: 12, color: '#9aa0a6', display: 'block', marginBottom: 4 }}>
            Beschreibung (optional)
          </span>
          <textarea
            value={beschreibung}
            onChange={e => setBeschreibung(e.target.value)}
            placeholder="Wozu dient dieses Objekt?"
            rows={3}
            style={{ ...inputStyle, resize: 'vertical' }}
          />
        </label>

        {fehler && (
          <div style={{
            background: '#5f1d1d', color: '#fff', padding: '8px 12px',
            borderRadius: 6, marginBottom: 12, fontSize: 12,
          }}>
            {fehler}
          </div>
        )}

        <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
          <button
            onClick={onAbbruch}
            disabled={busy}
            style={{
              background: '#2a2e35', color: '#e8eaed', border: 'none',
              borderRadius: 6, padding: '8px 16px', cursor: 'pointer',
              fontFamily: 'system-ui, sans-serif', fontSize: 13,
            }}
          >
            Abbrechen
          </button>
          <button
            onClick={() => void erstellen()}
            disabled={busy || !titel.trim()}
            style={{
              background: '#4c8bf5', color: '#fff', border: 'none',
              borderRadius: 6, padding: '8px 16px',
              cursor: busy || !titel.trim() ? 'not-allowed' : 'pointer',
              fontFamily: 'system-ui, sans-serif', fontSize: 13, fontWeight: 600,
              opacity: busy || !titel.trim() ? 0.5 : 1,
            }}
          >
            {busy ? 'Erstelle…' : 'Erstellen'}
          </button>
        </div>
      </div>
    </div>
  )
}
