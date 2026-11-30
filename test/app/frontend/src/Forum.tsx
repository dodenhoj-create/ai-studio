// Julyve AI Studio - Enterprise AI Software Factory
// Copyright (c) 2026 Architekturbuero fuer KI / Julyve
// Licensed under the Julyve AI Studio License (JASL) v1.0
// Commercial use: 0.5% of annual IT OpEx. Contact: info@julyve.de

// Forum-View (§20): Kategorien, Threads, Posts mit Suche.
//
// Views:
//   kategorien → threadliste → thread (mit Posts)
//
// Nur eingeloggte User können schreiben (Threads/Posts erstellen).
// Lesen ist öffentlich.

import { useCallback, useEffect, useState } from 'react'
import {
  api, authToken, type AuthUser, type ForumKategorie,
  type ForumSucheTreffer, type ForumThread,
} from './api'

// ---------------------------------------------------------------- Typen

type ForumView =
  | { art: 'kategorien' }
  | { art: 'threadliste'; kategorie: ForumKategorie }
  | { art: 'thread'; thread: ForumThread }

// ---------------------------------------------------------------- Hauptkomponente

export default function Forum({ user }: { user: AuthUser | null }) {
  const [view, setView] = useState<ForumView>({ art: 'kategorien' })
  const [kategorien, setKategorien] = useState<ForumKategorie[]>([])
  const [threads, setThreads] = useState<ForumThread[]>([])
  const [thread, setThread] = useState<ForumThread | null>(null)
  const [suchBegriff, setSuchBegriff] = useState('')
  const [suchTreffer, setSuchTreffer] = useState<ForumSucheTreffer[] | null>(null)
  const [fehler, setFehler] = useState('')
  const [busy, setBusy] = useState(false)
  // Formulare
  const [neuerThread, setNeuerThread] = useState({ titel: '', inhalt: '' })
  const [neuerPost, setNeuerPost] = useState('')
  const [zeigeThreadForm, setZeigeThreadForm] = useState(false)

  // ---------------------------------------------------------- Daten laden

  const ladenKategorien = useCallback(async () => {
    try {
      setKategorien(await api.forumKategorien())
      setFehler('')
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    }
  }, [])

  const ladenThreads = useCallback(async (kid: string) => {
    try {
      setThreads(await api.forumThreads(kid))
      setFehler('')
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    }
  }, [])

  const ladenThread = useCallback(async (tid: string) => {
    try {
      const t = await api.forumThread(tid)
      setThread(t)
      setFehler('')
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    }
  }, [])

  // Beim Mount: Kategorien laden
  useEffect(() => { void ladenKategorien() }, [ladenKategorien])

  // ---------------------------------------------------------- Suche

  const suchen = useCallback(async () => {
    if (!suchBegriff.trim()) {
      setSuchTreffer(null)
      return
    }
    try {
      setSuchTreffer(await api.forumSuche(suchBegriff))
      setFehler('')
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    }
  }, [suchBegriff])

  // ---------------------------------------------------------- Aktionen

  const threadErstellen = useCallback(async () => {
    if (view.art !== 'threadliste') return
    if (!neuerThread.titel.trim() || !neuerThread.inhalt.trim()) return
    setBusy(true)
    try {
      await api.forumThreadErstellen(view.kategorie.id, neuerThread.titel, neuerThread.inhalt)
      setNeuerThread({ titel: '', inhalt: '' })
      setZeigeThreadForm(false)
      await ladenThreads(view.kategorie.id)
      setFehler('')
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }, [view, neuerThread, ladenThreads])

  const postErstellen = useCallback(async () => {
    if (view.art !== 'thread' || !neuerPost.trim()) return
    setBusy(true)
    try {
      await api.forumPostErstellen(view.thread.id, neuerPost)
      setNeuerPost('')
      await ladenThread(view.thread.id)
      setFehler('')
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }, [view, neuerPost, ladenThread])

  const threadLoeschen = useCallback(async (tid: string) => {
    if (!window.confirm('Thread wirklich löschen?')) return
    try {
      await api.forumThreadLoeschen(tid)
      if (view.art === 'threadliste') {
        await ladenThreads(view.kategorie.id)
      } else if (view.art === 'thread') {
        setView({ art: 'kategorien' })
        await ladenKategorien()
      }
      setFehler('')
    } catch (e) {
      setFehler(e instanceof Error ? e.message : String(e))
    }
  }, [view, ladenThreads, ladenKategorien])

  // ---------------------------------------------------------- Render

  const eingeloggt = user !== null && authToken() !== null

  return (
    <div style={{
      padding: '24px 28px', maxWidth: 900, margin: '0 auto',
      fontFamily: 'system-ui, sans-serif', color: '#e8eaed',
    }}>
      {/* Header + Suche */}
      <div style={{
        display: 'flex', alignItems: 'center', gap: 12, marginBottom: 20,
        flexWrap: 'wrap',
      }}>
        <h1 style={{ fontSize: 22, margin: 0 }}>💬 Forum</h1>
        <div style={{ flex: 1, minWidth: 200, display: 'flex', gap: 8 }}>
          <input
            type="text"
            placeholder="Suchen…"
            value={suchBegriff}
            onChange={e => setSuchBegriff(e.target.value)}
            onKeyDown={e => e.key === 'Enter' && void suchen()}
            style={{
              flex: 1, padding: '7px 12px', fontSize: 13, borderRadius: 6,
              border: '1px solid #3d5175', background: '#14161a', color: '#e8eaed',
              fontFamily: 'system-ui, sans-serif',
            }}
          />
          <button
            type="button"
            onClick={() => void suchen()}
            style={{
              background: '#2a3b52', color: '#e8eaed', border: '1px solid #3d5175',
              borderRadius: 6, padding: '7px 14px', fontSize: 13, cursor: 'pointer',
            }}
          >Suchen</button>
        </div>
      </div>

      {fehler && (
        <div style={{
          background: '#5f1d1d', color: '#fff', borderRadius: 6,
          padding: '8px 14px', fontSize: 13, marginBottom: 16,
        }}>{fehler}</div>
      )}

      {/* Suchergebnisse */}
      {suchTreffer !== null && (
        <div style={{ marginBottom: 20 }}>
          <div style={{
            display: 'flex', alignItems: 'center', justifyContent: 'space-between',
            marginBottom: 10,
          }}>
            <h2 style={{ fontSize: 15, margin: 0, color: '#9aa0a6' }}>
              {suchTreffer.length} Treffer für „{suchBegriff}"
            </h2>
            <button
              type="button"
              onClick={() => { setSuchTreffer(null); setSuchBegriff('') }}
              style={{
                background: 'transparent', border: 'none', color: '#4c8bf5',
                fontSize: 12, cursor: 'pointer',
              }}
            >Zurück zum Forum</button>
          </div>
          {suchTreffer.length === 0 && (
            <div style={{ color: '#6b7280', fontSize: 13 }}>Keine Treffer gefunden.</div>
          )}
          {suchTreffer.map(t => (
            <div
              key={`${t.thread_id}-${t.post_id ?? t.thread_id}`}
              onClick={() => {
                void (async () => {
                  await ladenThread(t.thread_id)
                  setSuchTreffer(null)
                  setSuchBegriff('')
                })()
              }}
              style={{
                padding: '10px 14px', borderRadius: 6, cursor: 'pointer',
                background: '#1e2128', border: '1px solid #2a2e35',
                marginBottom: 6,
              }}
            >
              <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                <span style={{ fontSize: 11, color: '#6b7280' }}>
                  {t.typ === 'thread' ? '📄 Thread' : '💬 Post'}
                </span>
                <span style={{ fontSize: 13, fontWeight: 600 }}>{t.titel}</span>
                <span style={{ fontSize: 11, color: '#6b7280' }}>
                  {t.kategorie_name} · {t.autor}
                </span>
              </div>
              {t.snippet && (
                <div style={{
                  fontSize: 12, color: '#9aa0a6', marginTop: 4,
                  fontStyle: 'italic',
                }}>{t.snippet}</div>
              )}
            </div>
          ))}
        </div>
      )}

      {/* Haupt-Views */}
      {suchTreffer === null && (
        <>
          {/* Kategorien-Übersicht */}
          {view.art === 'kategorien' && (
            <div>
              {kategorien.length === 0 && (
                <div style={{ color: '#6b7280', fontSize: 13 }}>Lade Kategorien…</div>
              )}
              {kategorien.map(k => (
                <div
                  key={k.id}
                  onClick={() => {
                    setView({ art: 'threadliste', kategorie: k })
                    void ladenThreads(k.id)
                    setZeigeThreadForm(false)
                  }}
                  style={{
                    padding: '14px 18px', borderRadius: 8, cursor: 'pointer',
                    background: '#1e2128', border: '1px solid #2a2e35',
                    marginBottom: 8, display: 'flex', alignItems: 'center',
                    justifyContent: 'space-between', gap: 12,
                  }}
                >
                  <div>
                    <div style={{ fontSize: 15, fontWeight: 600 }}>{k.name}</div>
                    {k.beschreibung && (
                      <div style={{ fontSize: 12, color: '#9aa0a6', marginTop: 2 }}>
                        {k.beschreibung}
                      </div>
                    )}
                  </div>
                  <div style={{ textAlign: 'right', fontSize: 12, color: '#6b7280', whiteSpace: 'nowrap' }}>
                    <div>{k.anzahl_threads} Thread{k.anzahl_threads !== 1 ? 's' : ''}</div>
                    {k.letzter_post && (
                      <div style={{ marginTop: 2 }}>
                        Letzter: {k.letzter_post.autor}
                      </div>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* Thread-Liste */}
          {view.art === 'threadliste' && (
            <div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 16 }}>
                <button
                  type="button"
                  onClick={() => setView({ art: 'kategorien' })}
                  style={{
                    background: 'transparent', border: 'none', color: '#4c8bf5',
                    fontSize: 13, cursor: 'pointer', padding: '4px 8px',
                  }}
                >← Kategorien</button>
                <h2 style={{ fontSize: 18, margin: 0, flex: 1 }}>{view.kategorie.name}</h2>
                {eingeloggt && (
                  <button
                    type="button"
                    onClick={() => setZeigeThreadForm(!zeigeThreadForm)}
                    style={{
                      background: '#4c8bf5', color: '#fff', border: 'none',
                      borderRadius: 6, padding: '8px 16px', fontSize: 13,
                      cursor: 'pointer',
                    }}
                  >+ Neuer Thread</button>
                )}
              </div>

              {/* Thread-Formular */}
              {zeigeThreadForm && eingeloggt && (
                <div style={{
                  padding: '14px 18px', borderRadius: 8,
                  background: '#1e2128', border: '1px solid #2a2e35',
                  marginBottom: 16,
                }}>
                  <input
                    type="text"
                    placeholder="Thread-Titel"
                    value={neuerThread.titel}
                    onChange={e => setNeuerThread(prev => ({ ...prev, titel: e.target.value }))}
                    style={{
                      width: '100%', padding: '8px 12px', fontSize: 14,
                      borderRadius: 6, border: '1px solid #3d5175',
                      background: '#14161a', color: '#e8eaed',
                      marginBottom: 10, boxSizing: 'border-box',
                      fontFamily: 'system-ui, sans-serif',
                    }}
                  />
                  <textarea
                    placeholder="Inhalt des ersten Posts…"
                    value={neuerThread.inhalt}
                    onChange={e => setNeuerThread(prev => ({ ...prev, inhalt: e.target.value }))}
                    rows={4}
                    style={{
                      width: '100%', padding: '8px 12px', fontSize: 13,
                      borderRadius: 6, border: '1px solid #3d5175',
                      background: '#14161a', color: '#e8eaed',
                      marginBottom: 10, boxSizing: 'border-box',
                      fontFamily: 'system-ui, sans-serif', resize: 'vertical',
                    }}
                  />
                  <div style={{ display: 'flex', gap: 8 }}>
                    <button
                      type="button"
                      onClick={() => { setZeigeThreadForm(false); setNeuerThread({ titel: '', inhalt: '' }) }}
                      style={{
                        background: 'transparent', color: '#9aa0a6',
                        border: '1px solid #2a2e35', borderRadius: 6,
                        padding: '7px 14px', fontSize: 13, cursor: 'pointer',
                      }}
                    >Abbrechen</button>
                    <button
                      type="button"
                      disabled={busy || !neuerThread.titel.trim() || !neuerThread.inhalt.trim()}
                      onClick={() => void threadErstellen()}
                      style={{
                        background: '#4c8bf5', color: '#fff', border: 'none',
                        borderRadius: 6, padding: '7px 14px', fontSize: 13,
                        cursor: busy || !neuerThread.titel.trim() || !neuerThread.inhalt.trim() ? 'not-allowed' : 'pointer',
                        opacity: busy || !neuerThread.titel.trim() || !neuerThread.inhalt.trim() ? 0.5 : 1,
                      }}
                    >{busy ? '…' : 'Erstellen'}</button>
                  </div>
                </div>
              )}

              {/* Threads */}
              {threads.length === 0 ? (
                <div style={{ color: '#6b7280', fontSize: 13 }}>
                  Noch keine Threads in dieser Kategorie.
                </div>
              ) : (
                threads.map(t => (
                  <div
                    key={t.id}
                    onClick={() => {
                      setView({ art: 'thread', thread: t })
                      void ladenThread(t.id)
                    }}
                    style={{
                      padding: '12px 16px', borderRadius: 8, cursor: 'pointer',
                      background: '#1e2128', border: '1px solid #2a2e35',
                      marginBottom: 6,
                    }}
                  >
                    <div style={{
                      display: 'flex', alignItems: 'center',
                      justifyContent: 'space-between', gap: 10,
                    }}>
                      <div style={{ fontSize: 14, fontWeight: 600 }}>{t.titel}</div>
                      <div style={{ fontSize: 11, color: '#6b7280', whiteSpace: 'nowrap' }}>
                        {t.anzahl_posts} Post{t.anzahl_posts !== 1 ? 's' : ''}
                      </div>
                    </div>
                    <div style={{ fontSize: 12, color: '#6b7280', marginTop: 4 }}>
                      {t.autor_name} · {t.created.slice(0, 16)}
                      {t.letzter_post && (
                        <span> · Letzter: {t.letzter_post.autor}</span>
                      )}
                    </div>
                  </div>
                ))
              )}
            </div>
          )}

          {/* Thread-Ansicht mit Posts */}
          {view.art === 'thread' && thread && (
            <div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 16 }}>
                <button
                  type="button"
                  onClick={() => {
                    const kat = kategorien.find(k => k.id === view.thread.kategorie_id)
                    if (kat) {
                      setView({ art: 'threadliste', kategorie: kat })
                      void ladenThreads(kat.id)
                    }
                  }}
                  style={{
                    background: 'transparent', border: 'none', color: '#4c8bf5',
                    fontSize: 13, cursor: 'pointer', padding: '4px 8px',
                  }}
                >← Threads</button>
                <h2 style={{ fontSize: 18, margin: 0, flex: 1 }}>{thread.titel}</h2>
                {eingeloggt && (thread.autor_id === user?.id || user?.rolle === 'admin') && (
                  <button
                    type="button"
                    onClick={() => void threadLoeschen(thread.id)}
                    style={{
                      background: 'transparent', color: '#ef4444',
                      border: '1px solid #ef4444', borderRadius: 6,
                      padding: '5px 10px', fontSize: 12, cursor: 'pointer',
                    }}
                  >Löschen</button>
                )}
              </div>

              {/* Posts */}
              {(thread.posts ?? []).map(p => (
                <div
                  key={p.id}
                  style={{
                    padding: '14px 18px', borderRadius: 8,
                    background: '#1e2128', border: '1px solid #2a2e35',
                    marginBottom: 8,
                  }}
                >
                  <div style={{
                    display: 'flex', alignItems: 'center', gap: 8,
                    marginBottom: 8,
                  }}>
                    <span style={{
                      width: 28, height: 28, borderRadius: '50%',
                      background: '#2a3b52', color: '#e8eaed',
                      fontSize: 12, fontWeight: 700,
                      display: 'inline-flex', alignItems: 'center',
                      justifyContent: 'center',
                    }}>{p.autor_name.slice(0, 2).toUpperCase()}</span>
                    <span style={{ fontSize: 13, fontWeight: 600 }}>{p.autor_name}</span>
                    <span style={{ fontSize: 11, color: '#6b7280' }}>
                      {p.created.slice(0, 16)}
                    </span>
                    {eingeloggt && (p.autor_id === user?.id || user?.rolle === 'admin') && (
                      <button
                        type="button"
                        onClick={async () => {
                          if (!window.confirm('Post löschen?')) return
                          try {
                            await api.forumPostLoeschen(thread.id, p.id)
                            await ladenThread(thread.id)
                          } catch (e) {
                            setFehler(e instanceof Error ? e.message : String(e))
                          }
                        }}
                        style={{
                          marginLeft: 'auto', background: 'transparent',
                          color: '#ef4444', border: 'none', fontSize: 12,
                          cursor: 'pointer',
                        }}
                      >🗑</button>
                    )}
                  </div>
                  <div style={{
                    fontSize: 14, lineHeight: 1.6, whiteSpace: 'pre-wrap',
                    color: '#e8eaed',
                  }}>{p.inhalt}</div>
                </div>
              ))}

              {/* Neuer Post */}
              {eingeloggt ? (
                <div style={{
                  padding: '14px 18px', borderRadius: 8,
                  background: '#1e2128', border: '1px solid #2a2e35',
                  marginTop: 12,
                }}>
                  <div style={{ fontSize: 13, color: '#9aa0a6', marginBottom: 8 }}>
                    Antwort schreiben als <strong>{user?.name}</strong>
                  </div>
                  <textarea
                    placeholder="Deine Antwort…"
                    value={neuerPost}
                    onChange={e => setNeuerPost(e.target.value)}
                    rows={3}
                    style={{
                      width: '100%', padding: '8px 12px', fontSize: 13,
                      borderRadius: 6, border: '1px solid #3d5175',
                      background: '#14161a', color: '#e8eaed',
                      marginBottom: 10, boxSizing: 'border-box',
                      fontFamily: 'system-ui, sans-serif', resize: 'vertical',
                    }}
                  />
                  <button
                    type="button"
                    disabled={busy || !neuerPost.trim()}
                    onClick={() => void postErstellen()}
                    style={{
                      background: '#4c8bf5', color: '#fff', border: 'none',
                      borderRadius: 6, padding: '7px 14px', fontSize: 13,
                      cursor: busy || !neuerPost.trim() ? 'not-allowed' : 'pointer',
                      opacity: busy || !neuerPost.trim() ? 0.5 : 1,
                    }}
                  >{busy ? '…' : 'Antworten'}</button>
                </div>
              ) : (
                <div style={{
                  padding: '12px 16px', borderRadius: 8,
                  background: '#1e2128', border: '1px solid #2a2e35',
                  marginTop: 12, fontSize: 13, color: '#6b7280',
                  textAlign: 'center',
                }}>
                  Zum Antworten bitte einloggen.
                </div>
              )}
            </div>
          )}
        </>
      )}
    </div>
  )
}
