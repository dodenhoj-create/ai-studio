// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, type Objekt } from './api'

interface Props {
  /** Nach erfolgreichem Import: neue Wurzel-Idee übergeben (wird geöffnet). */
  onErstellt: (objekt: Objekt) => void
  onAbbruch: () => void
}

/** §18.13: Erlaubte Upload-Typen — inkl. Spec/Bilder. */
const ERLAUBTE_ENDUNGEN = [
  // Primär
  '.accdb', '.mdb', '.zip', '.tar', '.tar.gz', '.tgz', '.tar.bz2', '.tbz2',
  '.gz', '.py', '.js', '.ts', '.nat', '.bas', '.java', '.cs', '.go', '.rb',
  '.exe', '.dll', '.asar', '.so', '.dylib', '.har',
  // Natural (v009 Kapitel 14a)
  '.nsp', '.nsm', '.nsa', '.nsd', '.nsl', '.nsh',
  // Sekundär
  '.sql', '.csv', '.txt', '.json', '.md', '.xml',
  '.xlsm', '.xlsx', '.xls', '.docx', '.doc', '.pdf',
  '.png', '.jpg', '.jpeg', '.webp',
]

/** §18.13: Spec-Dateitypen (werden separaten Upload-Zone gezeigt). */
const SPEC_ENDUNGEN = ['.pdf', '.docx', '.doc', '.md', '.txt']

const BTN: React.CSSProperties = {
  background: '#2a2e35', color: '#e8eaed', border: 'none',
  borderRadius: 6, padding: '8px 16px', fontSize: 13, minHeight: 36,
  fontFamily: 'system-ui, sans-serif', cursor: 'pointer',
}

const BTN_PRIMAER: React.CSSProperties = {
  ...BTN, background: '#4c8bf5', color: '#fff', fontWeight: 600,
}

/** §18.21: Import-Quellen-Modus. */
type QuellModus = 'dateien' | 'url'

/** Frontend-seitige Typ-Erkennung (Spiegel von import_handler.erkenne_input_typ). */
function erkenneInputTyp(name: string): string {
  const n = name.toLowerCase()
  if (n.endsWith('.tar.gz') || n.endsWith('.tar.bz2')) return 'Archiv'
  const ext = '.' + (n.split('.').pop() ?? '')
  const map: Record<string, string> = {
    '.accdb': 'Access-DB', '.mdb': 'Access-DB',
    '.py': 'Quellcode', '.js': 'Quellcode', '.ts': 'Quellcode',
    '.nat': 'Quellcode', '.bas': 'Quellcode', '.java': 'Quellcode',
    '.cs': 'Quellcode', '.go': 'Quellcode', '.rb': 'Quellcode',
    '.pdf': 'Spezifikation', '.docx': 'Spezifikation', '.doc': 'Spezifikation',
    '.md': 'Spezifikation', '.txt': 'Spezifikation',
    '.zip': 'Archiv', '.tar': 'Archiv', '.tgz': 'Archiv', '.tbz2': 'Archiv',
    '.gz': 'Archiv',
    '.exe': 'Binary', '.dll': 'Binary', '.so': 'Binary', '.dylib': 'Binary',
    '.asar': 'Electron',
    '.csv': 'Daten', '.json': 'Daten', '.xlsx': 'Daten', '.xls': 'Daten',
    '.xlsm': 'Daten', '.xml': 'Daten',
    '.sql': 'SQL',
    '.png': 'Bild', '.jpg': 'Bild', '.jpeg': 'Bild', '.webp': 'Bild',
    '.har': 'Network-Capture',
    // Natural (v009 Kapitel 14a)
    '.nsp': 'Natural Program', '.nsm': 'Natural Map',
    '.nsa': 'Natural Adapter', '.nsd': 'Natural DDM',
    '.nsl': 'Natural Data Area', '.nsh': 'Natural Helproutine',
  }
  return map[ext] ?? 'Sonstiges'
}

/** §18.21: Auto-Vorschlag für den Projektnamen (aus erster Datei / URL-Host). */
function vorschlagAusInputs(dateien: File[], url: string): string {
  if (dateien.length > 0) {
    const stamm = dateien[0].name.replace(/\.[^.]+$/, '')
    return stamm || dateien[0].name
  }
  if (url.trim()) {
    try {
      const u = new URL(url.trim())
      return u.hostname || url.trim()
    } catch {
      return url.trim()
    }
  }
  return ''
}

/** Strategie-Vorschau aus den Typen (spiegelt bestimme_strategie grob). */
function strategieVorschau(
  modus: QuellModus, dateien: File[], specs: File[], url: string,
): string {
  const typen = new Set<string>()
  if (modus === 'dateien') dateien.forEach(f => typen.add(erkenneInputTyp(f.name)))
  specs.forEach(() => typen.add('Spezifikation'))
  if (modus === 'url' && url.trim()) typen.add('URL')

  const hat = (t: string) => typen.has(t)
  const specTeil = hat('Spezifikation') ? ' + Spec-Abgleich' : ''
  if (hat('Access-DB') && hat('Quellcode')) return `Full-Stack (DB + Code)${specTeil}`
  if (hat('Access-DB')) return `Phasierter DB-Import${specTeil}`
  if (modus === 'url' && url.trim()) return `Website-Analyse${specTeil}`
  if (hat('Quellcode')) return `Quellcode-Analyse${specTeil}`
  if (hat('Binary') || hat('Electron')) return `Binary-RE${specTeil}`
  if (hat('Archiv')) return `Archiv entpacken${specTeil}`
  return `Generische Analyse${specTeil}`
}

/**
 * Import-Dialog §18.21: Projektnamen + Datei/URL-Toggle.
 *
 * - Pflichtfeld "Projektname" (frei wählbar, Auto-Vorschlag aus Input)
 * - Toggle Datei-Upload vs. URL-Modus
 * - Multi-File-Dropzone (Datei-Modus) oder URL-Textfeld (URL-Modus)
 * - "Spec hinzufügen"-Toggle mit eigener Upload-Zone
 * - Vorschau der erkannten Inputs und der abgeleiteten Strategie
 *
 * ALLE Inputs in einem Dialog-Abschicken erzeugen EIN gemeinsames
 * Wurzel-Objekt (statt wie früher eines pro Datei).
 */
export default function ImportDialog({ onErstellt, onAbbruch }: Props) {
  const [projektName, setProjektName] = useState('')
  const [nameManuell, setNameManuell] = useState(false)  // User hat getippt?
  const [modus, setModus] = useState<QuellModus>('dateien')
  const [dateien, setDateien] = useState<File[]>([])
  const [specs, setSpecs] = useState<File[]>([])
  const [url, setUrl] = useState('')
  const [specModus, setSpecModus] = useState(false)
  const [busy, setBusy] = useState(false)
  const [fehler, setFehler] = useState('')
  const [statusText, setStatusText] = useState('')
  const [dragAktiv, setDragAktiv] = useState(false)
  const [dragSpecAktiv, setDragSpecAktiv] = useState(false)
  const inputRef = useRef<HTMLInputElement>(null)
  const specInputRef = useRef<HTMLInputElement>(null)
  const pollingRef = useRef<number | null>(null)
  const timerRef = useRef<number | null>(null)

  const stoppePolling = useCallback(() => {
    if (pollingRef.current !== null) window.clearInterval(pollingRef.current)
    if (timerRef.current !== null) window.clearTimeout(timerRef.current)
    pollingRef.current = null
    timerRef.current = null
  }, [])

  useEffect(() => stoppePolling, [stoppePolling])

  /** Auto-Vorschlag aktualisieren, solange User nicht manuell getippt hat. */
  useEffect(() => {
    if (!nameManuell) {
      setProjektName(vorschlagAusInputs(dateien, url))
    }
  }, [dateien, url, nameManuell])

  const dateienHinzufuegen = useCallback((neu: FileList | File[] | null) => {
    if (!neu) return
    const arr = Array.from(neu)
    const abgelehnt: string[] = []
    const ok: File[] = []
    for (const f of arr) {
      const ext = ('.' + (f.name.split('.').pop() ?? '')).toLowerCase()
      if (ERLAUBTE_ENDUNGEN.includes(ext)) ok.push(f)
      else abgelehnt.push(f.name)
    }
    if (abgelehnt.length > 0) {
      setFehler(`Nicht unterstützt: ${abgelehnt.join(', ')}`)
    } else {
      setFehler('')
    }
    if (ok.length > 0) setDateien(prev => [...prev, ...ok])
  }, [])

  const specsHinzufuegen = useCallback((neu: FileList | File[] | null) => {
    if (!neu) return
    const arr = Array.from(neu)
    const ok: File[] = []
    const abgelehnt: string[] = []
    for (const f of arr) {
      const ext = ('.' + (f.name.split('.').pop() ?? '')).toLowerCase()
      if (SPEC_ENDUNGEN.includes(ext)) ok.push(f)
      else abgelehnt.push(f.name)
    }
    if (abgelehnt.length > 0) {
      setFehler(`Spec muss PDF/DOCX/MD/TXT sein, abgelehnt: ${abgelehnt.join(', ')}`)
    } else {
      setFehler('')
    }
    if (ok.length > 0) setSpecs(prev => [...prev, ...ok])
  }, [])

  /** Wurzel laden und an den Aufrufer geben (schließt den Dialog). */
  const abschliessen = useCallback(async (wurzelId: string) => {
    stoppePolling()
    try {
      onErstellt(await api.objekt(wurzelId))
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
      setBusy(false)
    }
  }, [onErstellt, stoppePolling])

  const vorschau = useMemo(
    () => ((modus === 'dateien' && dateien.length + specs.length > 0) ||
           (modus === 'url' && url.trim()) || specs.length > 0
      ? strategieVorschau(modus, dateien, specs, url)
      : ''),
    [modus, dateien, specs, url])

  const nameOk = projektName.trim().length > 0
  const quellOk = modus === 'dateien'
    ? dateien.length + specs.length > 0
    : url.trim().length > 0 || specs.length > 0
  const kannStarten = !busy && nameOk && quellOk

  const hochladen = async () => {
    if (!kannStarten) return
    setBusy(true)
    setFehler('')
    setStatusText('Wird hochgeladen…')
    try {
      // Specs werden als gewöhnliche Dateien mitgeschickt — das Backend
      // erkennt sie an der Endung selbst als 'specification'.
      const alle: File[] = [...dateien, ...specs]
      const nameFeld = projektName.trim()
      let r: { wurzel_id: string }
      if (modus === 'url') {
        if (alle.length > 0) {
          // URL + Specs → Mixed-Endpoint
          r = await api.importierenMixed(alle, url.trim(), nameFeld)
        } else {
          // Reine URL → /api/import/url (JSON)
          r = await api.importierenUrl(url.trim(), nameFeld)
        }
      } else {
        r = await api.importierenMulti(alle, nameFeld)
      }
      setStatusText('Sidecar analysiert… (0 erkannt)')

      pollingRef.current = window.setInterval(async () => {
        try {
          const s = await api.importStatus(r.wurzel_id)
          setStatusText(`Sidecar analysiert… (${s.kinder_anzahl} Kinder)`)
          if (s.status === 'fertig') {
            await abschliessen(r.wurzel_id)
          } else if (s.status === 'fehler') {
            stoppePolling()
            setFehler(s.import_fehler || 'Sidecar-Verarbeitung fehlgeschlagen')
            setBusy(false)
          }
        } catch { /* Netzwerkfehler beim Polling ignorieren — nächster Tick retry */ }
      }, 2000)

      timerRef.current = window.setTimeout(() => {
        void abschliessen(r.wurzel_id)
      }, 30000)
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
      setStatusText('')
      setBusy(false)
    }
  }

  const onDrop = (e: React.DragEvent) => {
    e.preventDefault()
    setDragAktiv(false)
    dateienHinzufuegen(e.dataTransfer.files)
  }
  const onDropSpec = (e: React.DragEvent) => {
    e.preventDefault()
    setDragSpecAktiv(false)
    specsHinzufuegen(e.dataTransfer.files)
  }

  const schliessen = () => { if (!busy) onAbbruch() }

  const TAB_STIL = (aktiv: boolean): React.CSSProperties => ({
    ...BTN,
    background: aktiv ? '#4c8bf5' : '#2a2e35',
    color: aktiv ? '#fff' : '#9aa0a6',
    fontWeight: aktiv ? 600 : 400,
    flex: 1,
  })

  return (
    <div
      onClick={schliessen}
      data-testid="import-dialog"
      style={{
        position: 'fixed', inset: 0, background: 'rgba(0,0,0,.62)',
        display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 110,
        fontFamily: 'system-ui, sans-serif',
      }}
    >
      <div
        onClick={e => e.stopPropagation()}
        style={{
          background: '#1e2128', borderRadius: 10, padding: 22,
          width: 620, maxWidth: '94vw', border: '1px solid #2a2e35',
          boxShadow: '0 12px 32px rgba(0,0,0,.55)',
          maxHeight: '90vh', overflowY: 'auto',
        }}
      >
        <h3 style={{ margin: '0 0 6px', fontSize: 17 }}>
          📦 Neues Reverse Engineering Projekt
        </h3>
        <p style={{ color: '#9aa0a6', fontSize: 12, margin: '0 0 16px', lineHeight: 1.5 }}>
          Projektname frei wählen, Quelle per Datei-Upload oder URL — alle Inputs
          landen unter <strong>einer gemeinsamen Wurzel</strong>. Das Tool erkennt
          Input-Typen automatisch und leitet die Analyse-Strategie ab.
        </p>

        {/* §18.21: Projektnamen-Pflichtfeld */}
        <div style={{ marginBottom: 14 }}>
          <label style={{ fontSize: 12, color: '#9aa0a6', display: 'block', marginBottom: 4 }}>
            Projektname <span style={{ color: '#ef4444' }}>*</span>
            <span style={{ color: '#6b7280', marginLeft: 6 }}>
              (frei wählbar — Auto-Vorschlag aus Datei/URL solange nicht editiert)
            </span>
          </label>
          <input
            type="text"
            value={projektName}
            disabled={busy}
            onChange={e => { setProjektName(e.target.value); setNameManuell(true) }}
            placeholder="z. B. AVS — Anforderungsverfolgung"
            data-testid="import-name-input"
            style={{
              width: '100%', padding: '8px 10px', background: '#14161a',
              color: '#e8eaed', border: `1px solid ${nameOk ? '#2a2e35' : '#ef4444'}`,
              borderRadius: 6, fontSize: 13, fontFamily: 'inherit',
              boxSizing: 'border-box',
            }}
          />
        </div>

        {/* §18.21: Toggle Datei vs. URL */}
        <div style={{ marginBottom: 10 }}>
          <div style={{ fontSize: 11, color: '#9aa0a6', marginBottom: 6, letterSpacing: 0.5 }}>
            IMPORT-QUELLE
          </div>
          <div style={{ display: 'flex', gap: 6 }}>
            <button
              onClick={() => setModus('dateien')}
              disabled={busy}
              data-testid="import-modus-dateien"
              style={TAB_STIL(modus === 'dateien')}
            >📁 Dateien</button>
            <button
              onClick={() => setModus('url')}
              disabled={busy}
              data-testid="import-modus-url"
              style={TAB_STIL(modus === 'url')}
            >🔗 URL</button>
          </div>
        </div>

        {/* Datei-Modus: Multi-File-Dropzone */}
        {modus === 'dateien' && (
          <>
            <div
              onDragOver={e => { e.preventDefault(); setDragAktiv(true) }}
              onDragLeave={() => setDragAktiv(false)}
              onDrop={onDrop}
              onClick={() => { if (!busy) inputRef.current?.click() }}
              data-testid="import-dropzone"
              style={{
                border: `2px dashed ${dragAktiv ? '#4c8bf5' : '#2a2e35'}`,
                borderRadius: 8, padding: '20px 16px', textAlign: 'center',
                cursor: busy ? 'not-allowed' : 'pointer',
                background: dragAktiv ? 'rgba(76,139,245,0.08)' : '#14161a',
                color: dateien.length ? '#e8eaed' : '#9aa0a6', marginBottom: 10,
              }}
            >
              <input
                ref={inputRef}
                type="file"
                multiple
                data-testid="import-datei-input"
                style={{ display: 'none' }}
                disabled={busy}
                accept={ERLAUBTE_ENDUNGEN.join(',')}
                onChange={e => { dateienHinzufuegen(e.target.files); e.target.value = '' }}
              />
              <div style={{ fontSize: 20, marginBottom: 4 }}>📥</div>
              <div style={{ fontSize: 13 }}>
                {dateien.length
                  ? `${dateien.length} Datei(en) — klicken für weitere`
                  : 'Dateien hier ablegen oder klicken (Multi-Select)'}
              </div>
              <div style={{ fontSize: 10, color: '#6b7280', marginTop: 4 }}>
                .accdb .mdb .zip .py .js .ts .exe .dll .asar .sql .csv .json .pdf …
              </div>
            </div>
            {dateien.length > 0 && (
              <div style={{ marginBottom: 10, fontSize: 11, color: '#9aa0a6' }}>
                {dateien.map((f, i) => (
                  <div key={`${f.name}-${i}`} style={{ display: 'flex', justifyContent: 'space-between', padding: '3px 6px', background: '#14161a', borderRadius: 4, marginBottom: 4 }}>
                    <span>📄 {f.name} <em style={{ color: '#6b7280' }}>({erkenneInputTyp(f.name)})</em></span>
                    <button
                      onClick={() => setDateien(prev => prev.filter((_, j) => j !== i))}
                      disabled={busy}
                      style={{ ...BTN, padding: '0 8px', minHeight: 20, fontSize: 11, background: 'transparent', color: '#ef4444' }}
                    >✕</button>
                  </div>
                ))}
              </div>
            )}
          </>
        )}

        {/* URL-Modus: URL-Textfeld */}
        {modus === 'url' && (
          <div style={{ marginBottom: 10 }}>
            <label style={{ fontSize: 12, color: '#9aa0a6', display: 'block', marginBottom: 4 }}>
              URL (z. B. https://example.com)
            </label>
            <input
              type="url"
              value={url}
              disabled={busy}
              onChange={e => setUrl(e.target.value)}
              placeholder="https://…"
              data-testid="import-url-input"
              style={{
                width: '100%', padding: '8px 10px', background: '#14161a',
                color: '#e8eaed', border: '1px solid #2a2e35', borderRadius: 6,
                fontSize: 13, fontFamily: 'inherit', boxSizing: 'border-box',
              }}
            />
          </div>
        )}

        {/* Spec-Toggle */}
        <div style={{ marginBottom: 10 }}>
          <div style={{ fontSize: 11, color: '#9aa0a6', marginBottom: 6, letterSpacing: 0.5 }}>
            SPEZIFIKATION (OPTIONAL)
          </div>
          <label style={{ fontSize: 12, color: '#9aa0a6', display: 'flex', alignItems: 'center', gap: 6, cursor: 'pointer' }}>
            <input
              type="checkbox"
              checked={specModus}
              disabled={busy}
              onChange={e => setSpecModus(e.target.checked)}
              data-testid="import-spec-toggle"
            />
            Spec hinzufügen (für Spec-vs-Implementation-Abgleich)
          </label>
        </div>

        {specModus && (
          <div
            onDragOver={e => { e.preventDefault(); setDragSpecAktiv(true) }}
            onDragLeave={() => setDragSpecAktiv(false)}
            onDrop={onDropSpec}
            onClick={() => { if (!busy) specInputRef.current?.click() }}
            data-testid="import-spec-dropzone"
            style={{
              border: `2px dashed ${dragSpecAktiv ? '#a855f7' : '#2a2e35'}`,
              borderRadius: 8, padding: '14px 16px', textAlign: 'center',
              cursor: busy ? 'not-allowed' : 'pointer',
              background: dragSpecAktiv ? 'rgba(168,85,247,0.08)' : '#14161a',
              color: specs.length ? '#e8eaed' : '#9aa0a6', marginBottom: 10,
            }}
          >
            <input
              ref={specInputRef}
              type="file"
              multiple
              data-testid="import-spec-input"
              style={{ display: 'none' }}
              disabled={busy}
              accept={SPEC_ENDUNGEN.join(',')}
              onChange={e => { specsHinzufuegen(e.target.files); e.target.value = '' }}
            />
            <div style={{ fontSize: 16, marginBottom: 2 }}>📋</div>
            <div style={{ fontSize: 12 }}>
              {specs.length
                ? `${specs.length} Spec-Datei(en) — klicken für weitere`
                : 'Spec-Dateien hier ablegen (PDF, DOCX, MD, TXT)'}
            </div>
          </div>
        )}
        {specs.length > 0 && (
          <div style={{ marginBottom: 10, fontSize: 11, color: '#9aa0a6' }}>
            {specs.map((f, i) => (
              <div key={`${f.name}-${i}`} style={{ display: 'flex', justifyContent: 'space-between', padding: '3px 6px', background: '#1a141f', borderRadius: 4, marginBottom: 4 }}>
                <span>📋 {f.name}</span>
                <button
                  onClick={() => setSpecs(prev => prev.filter((_, j) => j !== i))}
                  disabled={busy}
                  style={{ ...BTN, padding: '0 8px', minHeight: 20, fontSize: 11, background: 'transparent', color: '#ef4444' }}
                >✕</button>
              </div>
            ))}
          </div>
        )}

        {/* Strategie-Vorschau */}
        {vorschau && (
          <div
            data-testid="import-strategie-vorschau"
            style={{
              background: 'rgba(76,139,245,0.08)', color: '#4c8bf5',
              padding: '8px 12px', borderRadius: 6, marginBottom: 12,
              fontSize: 12, border: '1px solid rgba(76,139,245,0.3)',
            }}
          >
            <strong>Erkannt:</strong> {vorschau}<br />
            <span style={{ color: '#9aa0a6', fontSize: 11 }}>
              {modus === 'dateien'
                ? `${dateien.length + specs.length} Datei(en)`
                : `1 URL${specs.length ? ` + ${specs.length} Spec-Datei(en)` : ''}`}
              {projektName.trim() ? ` → "${projektName.trim()}"` : ''}
            </span>
          </div>
        )}

        {fehler && (
          <div
            data-testid="import-fehler"
            style={{
              background: '#5f1d1d', color: '#fff', padding: '8px 12px',
              borderRadius: 6, marginBottom: 12, fontSize: 12,
            }}
          >
            {fehler}
          </div>
        )}

        {statusText && (
          <div
            data-testid="import-status"
            style={{
              background: 'rgba(168,85,247,0.08)', color: '#a855f7',
              padding: '8px 12px', borderRadius: 6, marginBottom: 12,
              fontSize: 12, border: '1px solid rgba(168,85,247,0.3)',
            }}
          >
            ⏳ {statusText}
          </div>
        )}

        <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
          <button onClick={schliessen} disabled={busy} data-testid="import-abbruch"
            style={BTN}>Abbrechen</button>
          <button
            onClick={() => void hochladen()}
            disabled={!kannStarten}
            data-testid="import-starten"
            style={{
              ...BTN_PRIMAER,
              cursor: kannStarten ? 'pointer' : 'not-allowed',
              opacity: kannStarten ? 1 : 0.5,
            }}
          >
            {busy ? 'Läuft…' : '⬆ Import starten'}
          </button>
        </div>
      </div>
    </div>
  )
}
