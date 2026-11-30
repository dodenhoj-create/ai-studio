// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

import { useCallback, useEffect, useState } from 'react'
import { api, type TemplateAntwort, type TemplateInfo } from './api'

interface Props {
  /** Ziel-Objekt, unter dem der Template-Baum entsteht (typisch die Idee). */
  zielId: string
  /** Angewendet: neue Objekte wurden erzeugt (Canvas soll neu laden). */
  onAngewendet: (antwort: TemplateAntwort) => void
  onAbbruch: () => void
}

const BTN: React.CSSProperties = {
  background: '#2a2e35', color: '#e8eaed', border: 'none',
  borderRadius: 6, padding: '8px 16px', fontSize: 13, minHeight: 36,
  fontFamily: 'system-ui, sans-serif', cursor: 'pointer',
}

const BTN_PRIMAER: React.CSSProperties = {
  ...BTN, background: '#7c3aed', color: '#fff', fontWeight: 600,
}

/**
 * Template-Dialog (Konzept §17.5): wiederverwendbare Architektur-Pattern.
 *
 * Zeigt alle Templates als Karten (Name + Beschreibung + Anzahl Objekte).
 * Ein Klick wendet das Template an: das Backend erzeugt unter dem Ziel-Objekt
 * einen Kind-Baum mit neuen IDs. Danach lädt der Aufrufer den Baum neu.
 */
export default function TemplateDialog({ zielId, onAngewendet, onAbbruch }: Props) {
  const [templates, setTemplates] = useState<TemplateInfo[] | null>(null)
  const [fehler, setFehler] = useState('')
  const [busy, setBusy] = useState<string | null>(null)

  useEffect(() => {
    let abbruch = false
    void api.templates()
      .then(r => { if (!abbruch) setTemplates(r.templates) })
      .catch(e => {
        if (!abbruch) setFehler(e instanceof Error ? e.message : String(e))
      })
    return () => { abbruch = true }
  }, [])

  const anwenden = useCallback(async (t: TemplateInfo) => {
    setBusy(t.id)
    setFehler('')
    try {
      const antwort = await api.templateAnwenden(t.id, zielId)
      onAngewendet(antwort)
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
      setBusy(null)
    }
  }, [zielId, onAngewendet])

  const schliessen = () => { if (!busy) onAbbruch() }

  return (
    <div
      onClick={schliessen}
      data-testid="template-dialog"
      style={{
        position: 'fixed', inset: 0, background: 'rgba(0,0,0,.62)',
        display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 120,
        fontFamily: 'system-ui, sans-serif',
      }}
    >
      <div
        onClick={e => e.stopPropagation()}
        style={{
          background: '#1e2128', borderRadius: 10, padding: 22,
          width: 640, maxWidth: '94vw', maxHeight: '86vh', overflow: 'auto',
          border: '1px solid #2a2e35', boxShadow: '0 12px 32px rgba(0,0,0,.55)',
        }}
      >
        <h3 style={{ margin: '0 0 6px', fontSize: 17 }}>🧩 Template wählen</h3>
        <p style={{ color: '#9aa0a6', fontSize: 12, margin: '0 0 16px', lineHeight: 1.5 }}>
          Ein Template bringt eine fertige Objekt-Struktur mit (Module, Datenmodell,
          Docker-Artefakte). Die Objekte entstehen als Kinder unter diesem Objekt und
          lassen sich danach frei anpassen.
        </p>

        {fehler && (
          <div
            data-testid="template-fehler"
            style={{
              background: '#5f1d1d', color: '#fff', padding: '8px 12px',
              borderRadius: 6, marginBottom: 12, fontSize: 12,
            }}
          >{fehler}</div>
        )}

        {templates === null && !fehler && (
          <div style={{ color: '#9aa0a6', fontSize: 13 }}>Lade Templates…</div>
        )}

        {templates !== null && templates.length === 0 && (
          <div
            data-testid="template-leer"
            style={{ color: '#9aa0a6', fontSize: 13, padding: '12px 0' }}
          >
            Keine Templates vorhanden. Lege JSON-Dateien unter <code>templates/</code> an.
          </div>
        )}

        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          {(templates ?? []).map(t => (
            <div
              key={t.id}
              data-testid={`template-karte-${t.id}`}
              style={{
                background: '#14161a', border: '1px solid #2a2e35',
                borderRadius: 8, padding: 14, display: 'flex',
                flexDirection: 'column', gap: 6,
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <span style={{ fontWeight: 600, fontSize: 14, flex: 1 }}>
                  {t.name}
                </span>
                <span style={{ fontSize: 10, color: '#6b7280' }}>v{t.version}</span>
              </div>
              <div style={{ fontSize: 12.5, color: '#b6bcc6', lineHeight: 1.45 }}>
                {t.beschreibung}
              </div>
              <div style={{ display: 'flex', gap: 12, fontSize: 11, color: '#9aa0a6' }}>
                <span>🧩 {t.anzahl_objekte} Objekte</span>
                {t.typen.length > 0 && <span>🎯 {t.typen.join(', ')}</span>}
              </div>
              <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                <button
                  onClick={() => void anwenden(t)}
                  disabled={busy !== null}
                  data-testid={`template-anwenden-${t.id}`}
                  style={{
                    ...BTN_PRIMAER,
                    cursor: busy !== null ? 'not-allowed' : 'pointer',
                    opacity: busy !== null && busy !== t.id ? 0.5 : 1,
                  }}
                >
                  {busy === t.id ? 'Wende an…' : 'Anwenden'}
                </button>
              </div>
            </div>
          ))}
        </div>

        <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: 16 }}>
          <button onClick={schliessen} disabled={busy !== null}
            data-testid="template-abbruch" style={BTN}>Schließen</button>
        </div>
      </div>
    </div>
  )
}
