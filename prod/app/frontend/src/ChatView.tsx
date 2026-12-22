// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

/**
 * ChatView (v008 §2.3) — zentraler Sidecar-Chat-Einstieg.
 *
 * Linke Seitenleiste: Chat-Historie (Suche, Umbenennen, Löschen, Neuer Chat).
 * Zentraler Stream: Markdown mit Code-Blöcken (Syntax-Highlighting, Copy).
 * Eingabe: +-Upload (chat_attachments), Textarea (Shift+Enter = Umbruch).
 *
 * Transport (Konzept §3.1): NUR A2A an den Hermes-Sidecar — niemals direkt
 * an ein LLM. Bevorzugt POST /api/chat/sessions/{id}/stream (SSE: token/done),
 * fällt bei Stream-Fehler transparent auf den Blocking-Endpoint /message
 * zurück — beides läuft serverseitig über das A2A-Gateway mit Guardrails.
 */
import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import {
  api,
  authToken,
  type ChatHealth,
  type ChatNachrichtV008,
  type ChatSession,
  type EamNode,
} from './api'
import { aktiveWorkspaceId } from './UserMenu'
import { PublicVorlagenKopierenButton, pubVorlagenKontext, wechselZuZielWorkspace, istVorlagenRoot, type PubVorlagenKontext } from './PublicVorlagen'

// ---------------------------------------------------------------- Helfer

function dateiGroesse(bytes: number): string {
  if (bytes >= 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(1)} MB`
  if (bytes >= 1024) return `${Math.round(bytes / 1024)} KB`
  return `${bytes} B`
}

function authHeaderChat(): Record<string, string> {
  const t = authToken()
  return t ? { Authorization: `Bearer ${t}` } : {}
}

interface AngezeigteNachricht {
  key: string
  rolle: ChatNachrichtV008['sender_role'] | 'pending'
  text: string
  meta?: Record<string, unknown>
}

// ------------------------------------------------------------ Syntax-Highlighter

interface HighlightToken {
  text: string
  farbe: string
}

const FARB: Record<string, string> = {
  keyword: '#c678dd', string: '#98c379', zahl: '#d19a66',
  comment: '#5c6370', func: '#61afef', basis: '#abb2bf',
}

const KEYWOERTER = new Set([
  'def', 'class', 'import', 'from', 'return', 'if', 'elif', 'else', 'for',
  'while', 'try', 'except', 'finally', 'with', 'as', 'pass', 'raise', 'in',
  'not', 'and', 'or', 'is', 'lambda', 'yield', 'async', 'await', 'const',
  'let', 'var', 'function', 'export', 'new', 'null', 'true', 'false',
  'select', 'insert', 'update', 'delete', 'create', 'table', 'values', 'where',
  'docker', 'run', 'cmd', 'copy', 'workdir', 'expose', 'env',
])

const SYNTAX_REX = [
  '#[^\\n]*|//[^\\n]*',
  '"""[\\s\\S]*?"""',
  '"(?:[^"\\\\]|\\\\.)*"',
  "'(?:[^'\\\\]|\\\\.)*'",
  '`(?:[^`\\\\]|\\\\.)*`',
  '\\b\\d+(?:\\.\\d+)?\\b',
  '[A-Za-z_][A-Za-z0-9_]*',
].join('|')

/** Tokenize für Inline-Highlight (keine Dependencies). */
function highlighte(code: string): HighlightToken[] {
  const tokens: HighlightToken[] = []
  const rex = new RegExp(SYNTAX_REX, 'gm')
  let letzter = 0
  for (const m of code.matchAll(rex)) {
    const idx = m.index
    if (idx == null) continue
    if (idx > letzter) tokens.push({ text: code.slice(letzter, idx), farbe: FARB.basis })
    const roh = m[0]
    if (roh.startsWith('#') || roh.startsWith('//')) {
      tokens.push({ text: roh, farbe: FARB.comment })
    } else if (roh.startsWith('"') || roh.startsWith("'") || roh.startsWith('`')) {
      tokens.push({ text: roh, farbe: FARB.string })
    } else if (/^\d/.test(roh)) {
      tokens.push({ text: roh, farbe: FARB.zahl })
    } else if (code[idx + roh.length] === '(') {
      tokens.push({ text: roh, farbe: FARB.func })
    } else if (KEYWOERTER.has(roh.toLowerCase())) {
      tokens.push({ text: roh, farbe: FARB.keyword })
    } else {
      tokens.push({ text: roh, farbe: FARB.basis })
    }
    letzter = idx + roh.length
  }
  if (letzter < code.length) tokens.push({ text: code.slice(letzter), farbe: FARB.basis })
  return tokens
}

function CodeBlock({ code, sprache }: { code: string; sprache: string }) {
  const [kopiert, setKopiert] = useState(false)
  const tokens = useMemo(() => highlighte(code), [code])
  return (
    <div
      data-testid="chat-code-block"
      style={{
        position: 'relative', margin: '8px 0', borderRadius: 8,
        background: '#14161a', border: '1px solid #2a2e35', overflow: 'hidden',
      }}
    >
      <div style={{
        display: 'flex', justifyContent: 'space-between', alignItems: 'center',
        padding: '4px 10px', background: '#1b1e25', borderBottom: '1px solid #2a2e35',
        fontSize: 10.5, color: '#9aa0a6',
      }}>
        <span>{sprache || 'code'}</span>
        <button
          type="button"
          data-testid="chat-code-copy"
          onClick={() => {
            try { void navigator.clipboard.writeText(code) } catch { /* egal */ }
            setKopiert(true)
            setTimeout(() => setKopiert(false), 1500)
          }}
          style={{
            background: 'transparent', border: '1px solid #343941', borderRadius: 4,
            color: kopiert ? '#4caf50' : '#9aa0a6', fontSize: 10, padding: '1px 7px',
            cursor: 'pointer',
          }}
        >{kopiert ? '✓ kopiert' : 'kopieren'}</button>
      </div>
      <pre style={{
        margin: 0, padding: '8px 10px', overflowX: 'auto', fontSize: 12,
        lineHeight: 1.45, fontFamily: "'JetBrains Mono', Consolas, monospace",
      }}>
        <code>{tokens.map((t, i) => <span key={i} style={{ color: t.farbe }}>{t.text}</span>)}</code>
      </pre>
    </div>
  )
}

/** Inline: **fett**, *kursiv*, `code`, URLs. */
function InlineText({ text }: { text: string }) {
  const teile: ReactNode[] = []
  const rex = /(\*\*[^*]+\*\*)|(`[^`\n]+`)|(\*[^*\n]+\*)|(https?:\/\/[^\s)]+)/g
  let letzter = 0
  let k = 0
  for (const m of text.matchAll(rex)) {
    const idx = m.index
    if (idx == null) continue
    if (idx > letzter) teile.push(<span key={k++}>{text.slice(letzter, idx)}</span>)
    const roh = m[0]
    if (m[1]) teile.push(<strong key={k++}>{roh.slice(2, -2)}</strong>)
    else if (m[2]) teile.push(
      <code key={k++} style={{
        background: '#20242b', padding: '1px 5px', borderRadius: 4,
        fontSize: 12, color: '#e8b45a',
      }}>{roh.slice(1, -1)}</code>)
    else if (m[3]) teile.push(<em key={k++}>{roh.slice(1, -1)}</em>)
    else teile.push(
      <a key={k++} href={roh} target="_blank" rel="noreferrer" style={{ color: '#4c8bf5' }}>{roh}</a>)
    letzter = idx + roh.length
  }
  if (letzter < text.length) teile.push(<span key={k++}>{text.slice(letzter)}</span>)
  return <>{teile}</>
}

type MarkdownBlock =
  | { art: 'code'; code: string; sprache: string }
  | { art: 'text'; inhalt: string }

/** Markdown-Splitter: ```-Blöcke vs. Text. */
function zerteileMarkdown(text: string): MarkdownBlock[] {
  const out: MarkdownBlock[] = []
  const rex = /```([\w+-]*)\s*\n?([\s\S]*?)```/g
  let letzter = 0
  for (const m of text.matchAll(rex)) {
    const idx = m.index
    if (idx == null) continue
    if (idx > letzter) out.push({ art: 'text', inhalt: text.slice(letzter, idx) })
    out.push({ art: 'code', code: m[2] ?? '', sprache: m[1] || 'code' })
    letzter = idx + m[0].length
  }
  if (letzter < text.length) out.push({ art: 'text', inhalt: text.slice(letzter) })
  return out
}

function NachrichtenMarkdown({ text }: { text: string }) {
  const bloecke = useMemo(() => zerteileMarkdown(text), [text])
  return (
    <div data-testid="chat-meldung-markdown" style={{ maxWidth: '100%', overflowWrap: 'anywhere' }}>
      {bloecke.map((b, i) => b.art === 'code'
        ? <CodeBlock key={i} code={b.code} sprache={b.sprache} />
        : (
          <div key={i} style={{ whiteSpace: 'pre-wrap', lineHeight: 1.5, margin: '2px 0' }}>
            <InlineText text={b.inhalt} />
          </div>
        ))}
    </div>
  )
}

// ---------------------------------------------------------------- Bausteine

const ROLLE_LABEL: Record<string, string> = {
  user: 'Du',
  sidecar: 'Hermes Sidecar (A2A)',
  system: 'System',
  tool: 'Tool',
}

const miniBtn: CSSProperties = {
  background: 'transparent', border: 'none', color: '#9aa0a6', fontSize: 11,
  cursor: 'pointer', padding: '2px 4px', borderRadius: 4,
}

function NachrichtKarte({ nachricht }: { nachricht: AngezeigteNachricht }) {
  const istUser = nachricht.rolle === 'user'
  const istSystem = nachricht.rolle === 'system'
  const a2aMeta = (nachricht.meta?.a2a ?? null) as Record<string, unknown> | null
  return (
    <div
      data-testid="chat-msg"
      data-role={nachricht.rolle}
      style={{
        display: 'flex', flexDirection: 'column',
        alignItems: istUser ? 'flex-end' : 'flex-start', maxWidth: '86%',
      }}
    >
      <div style={{ fontSize: 10.5, color: '#6b7280', marginBottom: 3 }}>
        {ROLLE_LABEL[nachricht.rolle] ?? nachricht.rolle}
        {a2aMeta?.agent ? ` · ${String(a2aMeta.agent)}` : ''}
      </div>
      <div style={{
        padding: '9px 13px', borderRadius: 12, fontSize: 13.5,
        maxWidth: '100%', overflowX: 'auto',
        background: istUser ? '#1d2c4a' : istSystem ? '#2b1717' : '#1e2128',
        color: istSystem ? '#f28b82' : '#e8eaed',
        border: `1px solid ${istUser ? '#2c3d63' : istSystem ? '#5c2b2b' : '#2a2e35'}`,
      }}>
        {nachricht.rolle === 'pending'
          ? <span style={{ color: '#9aa0a6' }}>⟳ {nachricht.text || 'warte auf Sidecar…'}</span>
          : <NachrichtenMarkdown text={nachricht.text} />}
      </div>
    </div>
  )
}

// ---------------------------------------------------------------- ChatView

function ChatView({ aktiv }: { aktiv: boolean }) {
  const wsId = aktiveWorkspaceId() || '00000000-0000-0000-0000-000000000000'
  const [sessions, setSessions] = useState<ChatSession[]>([])
  const [aktiveSession, setAktiveSession] = useState<string | null>(null)
  const [nachrichten, setNachrichten] = useState<AngezeigteNachricht[]>([])
  const [eingabe, setEingabe] = useState('')
  const [suche, setSuche] = useState('')
  const [beschaeftigt, setBusy] = useState(false)
  const [sidecarStatus, setSidecarStatus] = useState<ChatHealth | null>(null)
  const [uploads, setUploads] = useState<File[]>([])
  const [fehler, setFehler] = useState('')
  const [umbenenneId, setUmbenenneId] = useState<string | null>(null)
  const [umbenenneText, setUmbenenneText] = useState('')
  const fileRef = useRef<HTMLInputElement | null>(null)
  const streamRef = useRef<HTMLDivElement | null>(null)
  const verlaufLade = useRef<string | null>(null)

  // t_e6bb502e (v008 §5.1/§4.2): 📦 Public Vorlagen in der Chat-Sidebar —
  // Wurzel-Vorlagen des Public Workspace listen, je Vorlage 1-Klick-Kopie
  // in den eigenen Workspace (Deep-Clone + Weiterleitung ins AI Studio).
  const [vorlagen, setVorlagen] = useState<{ ctx: PubVorlagenKontext; items: EamNode[] } | null>(null)
  useEffect(() => {
    if (!aktiv) return
    let da = true
    void (async () => {
      const k = await pubVorlagenKontext()
      if (!da || !k.publicWsId) { if (da) setVorlagen({ ctx: k, items: [] }); return }
      try {
        const inv = await api.eamInventory(k.publicWsId, { limit: 30 })
        if (da) setVorlagen({ ctx: k, items: inv.items })
      } catch {
        if (da) setVorlagen({ ctx: k, items: [] })
      }
    })()
    return () => { da = false }
  }, [aktiv])

  // ---------- Sessions laden
  const ladeSessions = useCallback(async (): Promise<ChatSession[]> => {
    try {
      const r = await api.chatSessions(wsId)
      setSessions(r.sessions)
      return r.sessions
    } catch { return [] }
  }, [wsId])

  // ---------- Health-Badge (Diagnose)
  useEffect(() => {
    if (!aktiv) return
    void api.chatHealth().then(setSidecarStatus).catch(() => setSidecarStatus(null))
  }, [aktiv])

  // ---------- Verlauf laden
  const ladeVerlauf = useCallback(async (sid: string) => {
    try {
      verlaufLade.current = sid
      const r = await api.chatVerlauf(sid, wsId)
      if (verlaufLade.current !== sid) return
      setNachrichten(r.messages.map(m => ({
        key: m.id, rolle: m.sender_role, text: m.content_markdown, meta: m.message_meta,
      })))
      setAktiveSession(sid)
      setFehler('')
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    }
  }, [wsId])

  useEffect(() => { if (aktiv) void ladeSessions() }, [aktiv, ladeSessions])

  // ---------- Neue Session
  const neueSession = useCallback(async () => {
    try {
      const s = await api.chatSessionErstellen(wsId)
      await ladeSessions()
      setAktiveSession(s.id)
      setNachrichten([])
      setFehler('')
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    }
  }, [wsId, ladeSessions])

  // ---------- Auto-Titel aus der ersten User-Nachricht
  const titelisiereFallsNeu = useCallback(async (sid: string, text: string) => {
    const s = sessions.find(x => x.id === sid)
    if (s && s.title === 'Neuer Chat' && text.trim()) {
      try { await api.chatUmbenennen(sid, wsId, text.slice(0, 60)) } catch { /* egal */ }
      void ladeSessions()
    }
  }, [sessions, wsId, ladeSessions])

  // ---------- SSE-Streaming-Versuch §3.1 (event: token/done/error)
  const sendeStreaming = useCallback(async (sid: string, text: string): Promise<boolean> => {
    const streamKey = `pending-${Date.now()}`
    setNachrichten(prev => [...prev, { key: streamKey, rolle: 'pending', text: '' }])
    try {
      const r = await fetch(
        `/api/chat/sessions/${encodeURIComponent(sid)}/stream`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', ...authHeaderChat() },
          body: JSON.stringify({ workspace_id: wsId, text }),
        })
      if (!r.ok || !r.body) throw new Error(`HTTP ${r.status}`)
      const reader = r.body.getReader()
      const decoder = new TextDecoder()
      let puffer = ''
      let fertig = false
      let hatFehler = false
      while (!fertig) {
        const { done, value } = await reader.read()
        if (done) break
        puffer += decoder.decode(value, { stream: true })
        const frames = puffer.split('\n\n')
        puffer = frames.pop() ?? ''
        for (const frame of frames) {
          const zeilen = frame.split('\n')
          const ereignis = (zeilen.find(l => l.startsWith('event: ')) ?? '').slice(7).trim()
          const datenZeile = zeilen.find(l => l.startsWith('data: ')) ?? ''
          const roh = datenZeile.slice(6)
          if (!ereignis || !roh) continue
          let daten: { delta?: string; text?: string; zustand?: string; error?: string } = {}
          try { daten = JSON.parse(roh) } catch { continue }
          if (ereignis === 'token') {
            const delta = daten.delta ?? ''
            setNachrichten(prev => prev.map(n =>
              n.key === streamKey
                ? { ...n, rolle: 'sidecar', text: n.text + delta }
                : n))
          } else if (ereignis === 'done') {
            const finalText = daten.text ?? ''
            setNachrichten(prev => prev.map(n =>
              n.key === streamKey
                ? { ...n, rolle: 'sidecar', text: finalText || n.text || '(leere Antwort)' }
                : n))
            fertig = true
          } else if (ereignis === 'error') {
            // Transport-/Server-Fehler: Blocking-Fallback (/message) wird im
            // Aufrufer getriggert — der persistiert den Verlauf sauber.
            setNachrichten(prev => prev.filter(n => n.key !== streamKey))
            fertig = true
            hatFehler = true
          }
        }
      }
      if (hatFehler) throw new Error('stream-error')
      if (!fertig) throw new Error('Stream endete ohne done-Event')
      return true
    } catch {
      setNachrichten(prev => prev.filter(n => n.key !== streamKey))
      return false
    }
  }, [wsId])

  // ---------- Senden (§2.3) — async via Queue (Befund 22.12.)
  const senden = useCallback(async () => {
    const text = eingabe.trim()
    if (!text || beschaeftigt) return
    setBusy(true)
    setFehler('')
    try {
      // 1) Session sicherstellen (kein Chat offen → still anlegen)
      let sid = aktiveSession
      if (!sid) {
        const s = await api.chatSessionErstellen(wsId)
        sid = s.id
        setAktiveSession(s.id)
        setNachrichten([])
        void ladeSessions()
      }
      // 2) Uploads zuerst hochladen (file_uri-Lager, §3.5)
      for (const f of uploads) {
        try { await api.chatUpload(sid, wsId, f) } catch (e) {
          setFehler(`Upload fehlgeschlagen (${f.name}): ${e instanceof Error ? e.message : e}`)
        }
      }
      setUploads([])
      // 3) Optimistische User-Nachricht
      setNachrichten(prev => [...prev, { key: `user-${Date.now()}`, rolle: 'user', text }])
      setEingabe('')
      void titelisiereFallsNeu(sid, text)

      // 4) Streaming-Versuch (SSE, §3.1) — nur für Kurzläufer viable.
      //    Bei Langläufern (>30s ohne Token) bricht der Timeout ab und
      //    der Blocking-Endpoint übernimmt mit Queue-Polling.
      const ok = await sendeStreaming(sid, text)
      if (!ok) {
        // 5) Blocking-Endpoint — gibt {queued: true, job_id} zurück wenn
        //    Queue aktiv (Befund 22.12.): Client pollt /api/queue/jobs/{job_id},
        //    lädt bei 'fertig' den Verlauf neu. Ohne Queue: synchrone Antwort.
        const r = await api.chatNachricht(sid, wsId, text)
        if (r.queued && r.job_id) {
          // Pending-Indicator
          const pendingKey = `pending-${Date.now()}`
          setNachrichten(prev => [...prev, {
            key: pendingKey, rolle: 'pending',
            text: 'Sidecar arbeitet (Async-Job)…',
          }])
          // Poll-Schleife via api.queueWarten (§19.9 — existierender Helper)
          try {
            const finalStatus = await api.queueWarten(r.job_id, {
              IntervallMs: 3000,
              maxMs: 1_800_000,  // 30 min max
            })
            if (finalStatus.status === 'fehlgeschlagen') {
              setFehler(`Sidecar-Job fehlgeschlagen: ${finalStatus.fehler ?? 'unbekannt'}`)
            }
          } catch (e) {
            setFehler(e instanceof Error ? e.message : String(e))
          }
          // Verlauf neu laden — der Job hat die Sidecar-Antwort in chat_messages gespeichert
          setNachrichten(prev => prev.filter(n => n.key !== pendingKey))
          await ladeVerlauf(sid)
        } else {
          setNachrichten(prev => {
            const ohneOptimistisch = prev.filter(n => n.rolle !== 'user')
            const serverSeite: AngezeigteNachricht[] = [{
              key: r.user_message.id, rolle: 'user',
              text: r.user_message.content_markdown, meta: r.user_message.message_meta,
            }]
            if (r.sidecar_message) {
              serverSeite.push({
                key: r.sidecar_message.id, rolle: 'sidecar',
                text: r.sidecar_message.content_markdown, meta: r.sidecar_message.message_meta,
              })
            }
            if (r.system_message) {
              serverSeite.push({
                key: r.system_message.id, rolle: 'system',
                text: r.system_message.content_markdown, meta: r.system_message.message_meta,
              })
            }
            return [...ohneOptimistisch, ...serverSeite]
          })
        }
      }
      setTimeout(() => void ladeSessions(), 400)
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }, [eingabe, beschaeftigt, aktiveSession, wsId, uploads, sendeStreaming, ladeSessions, ladeVerlauf, titelisiereFallsNeu])

  // ---------- Umbenennen / Löschen
  const speichereRename = useCallback(async (sid: string) => {
    setUmbenenneId(null)
    try {
      await api.chatUmbenennen(sid, wsId, umbenenneText)
      void ladeSessions()
    } catch (e) { setFehler(e instanceof Error ? e.message : String(e)) }
  }, [wsId, umbenenneText, ladeSessions])

  const loesche = useCallback(async (sid: string) => {
    try {
      await api.chatLoeschen(sid, wsId)
      if (aktiveSession === sid) {
        setAktiveSession(null)
        setNachrichten([])
      }
      void ladeSessions()
    } catch (e) { setFehler(e instanceof Error ? e.message : String(e)) }
  }, [wsId, aktiveSession, ladeSessions])

  // ---------- Suchfilter
  const sichtbare = useMemo(() => {
    const q = suche.trim().toLowerCase()
    if (!q) return sessions
    return sessions.filter(s => s.title.toLowerCase().includes(q))
  }, [sessions, suche])

  // ---------- Auto-Scroll
  useEffect(() => {
    streamRef.current?.scrollTo({ top: streamRef.current.scrollHeight })
  }, [nachrichten])

  const aktiverTitel = sessions.find(s => s.id === aktiveSession)?.title

  // ---------------------------------------------------------------- Render
  return (
    <div style={{
      flex: 1, display: 'flex', minHeight: 0, minWidth: 0, height: '100%',
      background: '#0d0f13', fontFamily: 'system-ui, sans-serif', overflow: 'hidden',
    }}>
      {/* Linke Seitenleiste: Chat-Historie (§2.3) */}
      <div data-testid="chat-sidebar" style={{
        width: 260, minWidth: 220, display: 'flex', flexDirection: 'column',
        borderRight: '1px solid #2a2e35', background: '#14161a',
      }}>
        <div style={{ padding: '10px 10px 6px' }}>
          <button
            type="button"
            data-testid="chat-neu-btn"
            onClick={() => void neueSession()}
            style={{
              width: '100%', padding: '8px 12px', borderRadius: 8,
              border: '1px solid #4c8bf5', background: '#1d2c4a', color: '#4c8bf5',
              fontWeight: 600, fontSize: 13, cursor: 'pointer',
              display: 'flex', alignItems: 'center', gap: 8,
            }}
          >
            <span style={{ fontSize: 15 }}>＋</span> Neuer Chat
          </button>
        </div>
        <div style={{ padding: '0 10px 8px' }}>
          <input
            data-testid="chat-suche"
            value={suche}
            onChange={e => setSuche(e.target.value)}
            placeholder="🔍 Chats filtern (lokal — nur diese Liste)"
            style={{
              width: '100%', boxSizing: 'border-box', padding: '6px 10px',
              borderRadius: 6, border: '1px solid #2a2e35', background: '#0d0f13',
              color: '#e8eaed', fontSize: 12,
            }}
          />
        </div>
        <div style={{ flex: 1, overflowY: 'auto', padding: '0 6px 8px' }}>
          {sichtbare.length === 0 && (
            <div style={{ padding: '14px 8px', fontSize: 12, color: '#6b7280' }}>
              Noch keine Chats — starte oben einen neuen Chat.
            </div>
          )}
          {sichtbare.map(s => (
            <div
              key={s.id}
              data-testid="chat-session-item"
              data-session-id={s.id}
              onClick={() => void ladeVerlauf(s.id)}
              style={{
                padding: '7px 9px', borderRadius: 6, cursor: 'pointer', marginBottom: 2,
                background: aktiveSession === s.id ? '#23262c' : 'transparent',
                border: aktiveSession === s.id ? '1px solid #343941' : '1px solid transparent',
              }}
            >
              {umbenenneId === s.id ? (
                <input
                  autoFocus
                  data-testid="chat-umbenennen-input"
                  value={umbenenneText}
                  onChange={e => setUmbenenneText(e.target.value)}
                  onKeyDown={e => {
                    if (e.key === 'Enter') void speichereRename(s.id)
                    if (e.key === 'Escape') setUmbenenneId(null)
                  }}
                  onClick={e => e.stopPropagation()}
                  style={{
                    width: '100%', boxSizing: 'border-box', padding: '2px 6px',
                    borderRadius: 4, border: '1px solid #4c8bf5', background: '#0d0f13',
                    color: '#e8eaed', fontSize: 12,
                  }}
                />
              ) : (
                <div style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
                  <span style={{
                    flex: 1, fontSize: 12.5, minWidth: 0,
                    color: aktiveSession === s.id ? '#e8eaed' : '#c3c7cd',
                    overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
                  }} title={s.title}>{s.is_pinned ? '📌 ' : ''}{s.title}</span>
                  <button type="button" title="Umbenennen" data-testid="chat-umbenennen-btn"
                    onClick={e => { e.stopPropagation(); setUmbenenneId(s.id); setUmbenenneText(s.title) }}
                    style={miniBtn}>✏️</button>
                  <button type="button" title="Löschen" data-testid="chat-loeschen-btn"
                    onClick={e => {
                      e.stopPropagation()
                      // Dogfood F2: Bestätigungsdialog — erst nach 'OK' löschen.
                      if (!window.confirm('Chat wirklich löschen?')) return
                      void loesche(s.id)
                    }}
                    style={miniBtn}>🗑️</button>
                </div>
              )}
              <div style={{ fontSize: 10, color: '#6b7280', marginTop: 2 }}>
                {s.updated_at
                  ? new Date(s.updated_at).toLocaleString('de-DE',
                    { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })
                  : ''}
              </div>
            </div>
          ))}
        </div>
        {/* t_e6bb502e (v008 §5.1): 📦 Public Vorlagen — Vorlagen-Gallery in
            der Chat-Sidebar. Je Vorlage 1-Klick-Kopie in den eigenen
            Workspace (Deep-Clone), danach Weiterleitung ins AI Studio. */}
        <div
          data-testid="chat-public-vorlagen"
          style={{
            borderTop: '1px solid #2a2e35', padding: '8px 10px',
            maxHeight: 200, overflowY: 'auto',
          }}
        >
          <div style={{ fontSize: 11, fontWeight: 600, color: '#9aa0a6', marginBottom: 4 }}>
            📦 Public Vorlagen
          </div>
          {!vorlagen && (
            <div style={{ fontSize: 10.5, color: '#6b7280' }}>Lade…</div>
          )}
          {vorlagen && !vorlagen.ctx.publicWsId && (
            <div style={{ fontSize: 10.5, color: '#6b7280' }}>
              Kein Public Workspace vorhanden.
            </div>
          )}
          {vorlagen?.ctx.publicWsId && vorlagen.items.filter(istVorlagenRoot).length === 0 && (
            <div style={{ fontSize: 10.5, color: '#6b7280' }}>
              Noch keine Vorlagen enthalten.
            </div>
          )}
          {vorlagen?.ctx.publicWsId && vorlagen.items.filter(istVorlagenRoot).slice(0, 12).map((v) => (
            <div
              key={v.id}
              style={{
                display: 'flex', alignItems: 'center', gap: 6,
                padding: '3px 0', fontSize: 11.5, color: '#c8cdd4',
              }}
            >
              <span style={{ flex: 1, minWidth: 0, overflow: 'hidden',
                textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}
                title={`${v.name} (${v.node_type})`}>
                {v.name}
              </span>
              <PublicVorlagenKopierenButton
                compact
                nodeId={v.id}
                zielWsId={vorlagen.ctx.zielWsId}
                onKopiert={(r) => {
                  if (r.ziel_wurzel_id) {
                    wechselZuZielWorkspace(String(vorlagen.ctx.zielWsId), r.ziel_wurzel_id)
                  }
                }}
              />
            </div>
          ))}
        </div>
      </div>

      {/* Rechts: Kopf + Stream + Eingabe */}
      <div style={{ flex: 1, display: 'flex', flexDirection: 'column', minWidth: 0 }}>
        <div data-testid="chat-kopf" style={{
          display: 'flex', alignItems: 'center', gap: 10, padding: '10px 16px',
          borderBottom: '1px solid #2a2e35', background: '#14161a',
        }}>
          <span style={{ fontSize: 16 }}>💬</span>
          <span style={{
            fontWeight: 600, fontSize: 14, color: '#e8eaed', flex: 1,
            overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
          }}>
            {aktiverTitel ?? 'Neuer Chat'}
          </span>
          <span
            data-testid="chat-sidecar-badge"
            title={sidecarStatus
              ? `Sidecar ${sidecarStatus.sidecar_erreichbar ? 'erreichbar' : 'NICHT erreichbar'} (${sidecarStatus.sidecar_url ?? '—'})`
              : 'Sidecar-Status unbekannt'}
            style={{
              fontSize: 10.5, padding: '2px 8px', borderRadius: 10, whiteSpace: 'nowrap',
              border: `1px solid ${sidecarStatus?.sidecar_erreichbar ? '#2e7d32' : '#8a6d3b'}`,
              background: sidecarStatus?.sidecar_erreichbar ? '#12331a' : '#33270f',
              color: sidecarStatus?.sidecar_erreichbar ? '#7ee08a' : '#e8c97a',
            }}
          >🔗 Sidecar {sidecarStatus?.sidecar_erreichbar ? 'online' : 'offline'}</span>
        </div>

        <div ref={streamRef} data-testid="chat-stream" style={{
          flex: 1, overflowY: 'auto', padding: '18px 22px', display: 'flex',
          flexDirection: 'column', gap: 14,
        }}>
          {nachrichten.length === 0 && (
            <div style={{ marginTop: 70, textAlign: 'center', color: '#6b7280', fontSize: 13.5 }}>
              <div style={{ fontSize: 34, marginBottom: 10 }}>💬</div>
              Starte ein Gespräch mit dem Hermes Sidecar via A2A.
              <div style={{ fontSize: 12, marginTop: 8, color: '#4b5563' }}>
                Brainstorming · Anforderungs-Engineering · Onboarding · Datei-Uploads (＋)
              </div>
            </div>
          )}
          {nachrichten.map(n => <NachrichtKarte key={n.key} nachricht={n} />)}
          {beschaeftigt && (
            <div data-testid="chat-typing" style={{ fontSize: 11.5, color: '#9aa0a6' }}>
              🛰️ Hermes Sidecar arbeitet (A2A)…
            </div>
          )}
          {fehler && (
            <div data-testid="chat-fehler" style={{
              fontSize: 12, color: '#f28b82', background: '#2b1717',
              border: '1px solid #5c2b2b', borderRadius: 6, padding: '7px 10px',
            }}>{fehler}</div>
          )}
        </div>

        <div style={{
          borderTop: '1px solid #2a2e35', background: '#14161a',
          padding: '10px 16px 12px',
        }}>
          {uploads.length > 0 && (
            <div data-testid="chat-upload-chips" style={{
              display: 'flex', flexWrap: 'wrap', gap: 6, paddingBottom: 8,
            }}>
              {uploads.map((f, i) => (
                <span key={i} style={{
                  display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 11,
                  padding: '3px 9px', borderRadius: 12, border: '1px solid #343941',
                  background: '#20242b', color: '#c3c7cd',
                }}>
                  📎 {f.name} ({dateiGroesse(f.size)})
                  <button type="button" title="Entfernen"
                    onClick={() => setUploads(u => u.filter((_, j) => j !== i))}
                    style={miniBtn}>✕</button>
                </span>
              ))}
            </div>
          )}
          <div style={{ display: 'flex', gap: 8, alignItems: 'flex-end' }}>
            <input
              ref={fileRef}
              type="file"
              data-testid="chat-upload-input"
              style={{ display: 'none' }}
              onChange={e => {
                const f = e.target.files?.[0]
                if (f) setUploads(u => [...u, f])
                e.target.value = ''
              }}
            />
            <button
              type="button"
              data-testid="chat-upload-btn"
              title="Datei hochladen (PDF, DOCX, SQL, .accdb, Binaries …)"
              aria-label="Datei hochladen"
              onClick={() => fileRef.current?.click()}
              style={{
                width: 34, height: 34, borderRadius: 8, border: '1px solid #343941',
                background: '#20242b', color: '#c3c7cd', fontSize: 16,
                cursor: 'pointer', flexShrink: 0,
              }}
            >＋</button>
            <textarea
              data-testid="chat-input"
              value={eingabe}
              onChange={e => setEingabe(e.target.value)}
              onKeyDown={e => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault()
                  void senden()
                }
              }}
              rows={2}
              placeholder="Nachricht an Hermes Sidecar schreiben... (Shift+Enter für Zeilenumbruch)"
              style={{
                flex: 1, resize: 'none', padding: '8px 12px', borderRadius: 10,
                border: '1px solid #2a2e35', background: '#0d0f13', color: '#e8eaed',
                fontSize: 13.5, lineHeight: 1.45, fontFamily: 'system-ui, sans-serif',
              }}
            />
            <button
              type="button"
              data-testid="chat-send-btn"
              disabled={beschaeftigt || !eingabe.trim()}
              onClick={() => void senden()}
              style={{
                padding: '9px 16px', borderRadius: 10, border: 'none',
                background: beschaeftigt || !eingabe.trim() ? '#2a2e35' : '#4c8bf5',
                color: beschaeftigt || !eingabe.trim() ? '#9aa0a6' : '#fff',
                fontWeight: 600, fontSize: 13,
                cursor: beschaeftigt ? 'wait' : 'pointer', flexShrink: 0,
              }}
            >{beschaeftigt ? '…' : 'Senden'}</button>
          </div>
        </div>
      </div>
    </div>
  )
}

export default ChatView
