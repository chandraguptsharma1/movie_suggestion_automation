"use client";

import Link from 'next/link';
import { useEffect, useState } from 'react';
import { API_BASE_URL, MEDIA_BASE_URL, withStudioKey } from '@/lib/api';

type Source = { id: number; title: string };
type Edition = { id: number; title: string; status: string; progress: number; message: string; source_project_id: number;
  video_ready: boolean; visual: { stage: string; artwork?: { image_url: string; label: string; starts_at: number }[]; events?: unknown[]; artwork_count: number } };
type Overview = { editions: Edition[]; openrouter: { configured_keys: number; vision_model: string; image_model: string } };

async function api(path = '', body?: unknown): Promise<any> {
  const res = await fetch(`${API_BASE_URL}/fan-theories/visual-editions${path}`, body === undefined ? {} : {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  });
  const data = await res.json();
  if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Visual edition request failed.');
  return data;
}

export function VisualEditionsPanel({ sources }: { sources: Source[] }) {
  const [data, setData] = useState<Overview | null>(null);
  const [source, setSource] = useState('');
  const [artworks, setArtworks] = useState(2);
  const [editingStyle, setEditingStyle] = useState<'chapter_evidence' | 'cinematic'>('chapter_evidence');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => {
    let active = true;
    async function poll() { try { const result = await api(); if (active) { setData(result); } } catch (err) { if (active) setError((err as Error).message); } }
    void poll(); const timer = setInterval(poll, 6000);
    return () => { active = false; clearInterval(timer); };
  }, []);
  async function act(path: string, body: unknown) {
    setBusy(true); setError('');
    try { await api(path, body); setData(await api()); } catch (err) { setError((err as Error).message); } finally { setBusy(false); }
  }
  const selected = source || String(sources[0]?.id || '');
  return <section className="rounded-2xl border border-cyan-400/20 bg-gradient-to-br from-cyan-500/5 to-violet-500/5 p-5">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div><p className="text-xs font-semibold uppercase tracking-widest text-cyan-300">New process · Visual Editions</p>
        <h2 className="mt-2 text-lg font-bold text-white">Explain the theory with scenes and artwork</h2>
        <p className="mt-2 max-w-3xl text-sm leading-6 text-slate-400">OpenRouter reviews timestamped trailer frames, matches events to the narration, and creates concept illustrations between trailer clips. Each edition keeps its own assets, Hindi captions and saved music.</p>
      </div>
      <span className="rounded-full border border-cyan-400/20 px-3 py-1 text-xs text-cyan-200">{data ? `${data.openrouter.configured_keys} OpenRouter keys` : 'Checking OpenRouter…'}</span>
    </div>
    <p className="mt-3 text-xs text-slate-500">Free models are selected by default. Artwork is labeled “AI concept / fan theory”. The visual edition is saved for review before upload.</p>
    <form className="mt-4 flex flex-wrap items-end gap-3" onSubmit={event => { event.preventDefault(); void act('', { source_project_id: Number(selected), artwork_count: artworks, editing_style: editingStyle }); }}>
      <label className="min-w-0 flex-1 text-xs text-slate-400">Source fan theory
        <select required value={selected} onChange={event => setSource(event.target.value)} className="mt-1 w-full min-w-0 rounded-lg border border-white/10 bg-slate-950 p-2.5 text-sm text-white">
          {!sources.length && <option value="">Create narration and download trailers first</option>}
          {sources.map(item => <option key={item.id} value={item.id}>#{item.id} · {item.title}</option>)}
        </select>
      </label>
      <label className="text-xs text-slate-400">Editing style
        <select value={editingStyle} onChange={event => setEditingStyle(event.target.value as 'chapter_evidence' | 'cinematic')} className="mt-1 block rounded-lg border border-white/10 bg-slate-950 p-2.5 text-sm text-white">
          <option value="chapter_evidence">Chapters and full-screen clues</option><option value="cinematic">Cinematic</option>
        </select>
      </label>
      <label className="text-xs text-slate-400">Artwork inserts
        <select value={artworks} onChange={event => setArtworks(Number(event.target.value))} className="mt-1 block rounded-lg border border-white/10 bg-slate-950 p-2.5 text-sm text-white">
          <option value={2}>2 concept artworks</option><option value={1}>1 concept artwork</option><option value={0}>Trailer events only</option>
        </select>
      </label>
      <button disabled={busy || !selected || !data?.openrouter.configured_keys} className="rounded-lg bg-cyan-500 px-4 py-2.5 text-sm font-semibold text-slate-950 disabled:opacity-40">{busy ? 'Starting…' : 'Create visual edition'}</button>
    </form>
    {error && <p role="alert" className="mt-3 text-sm text-red-300">{error}</p>}
    <div className="mt-5 grid gap-3 lg:grid-cols-2">{data?.editions.map(edition => <article key={edition.id} className="min-w-0 rounded-xl border border-white/10 bg-slate-950/50 p-4">
      <div className="flex flex-wrap justify-between gap-2"><h3 className="text-sm font-semibold text-white">{edition.title}</h3><span role="status" className="text-xs text-cyan-300">{edition.visual.stage.replaceAll('_', ' ')}</span></div>
      <progress aria-label="Visual edition progress" max={100} value={edition.progress} className="mt-3 h-1.5 w-full accent-cyan-400" />
      <p className={`mt-2 text-xs leading-5 ${edition.status === 'VISUAL_ERROR' ? 'text-red-300' : 'text-slate-400'}`}>{edition.message}</p>
      <p className="mt-2 text-xs text-slate-500">{edition.visual.events?.length || 0} observed trailer events · {edition.visual.artwork?.length || 0}/{edition.visual.artwork_count} artwork inserts</p>
      {!!edition.visual.artwork?.length && <div className="mt-3 flex gap-2">{edition.visual.artwork.map(art => <a key={art.image_url} href={withStudioKey(`${MEDIA_BASE_URL}${art.image_url}`)} target="_blank" rel="noreferrer" title={art.label}><img src={withStudioKey(`${MEDIA_BASE_URL}${art.image_url}`)} alt={art.label} className="h-28 w-20 rounded-lg object-cover" /></a>)}</div>}
      {edition.video_ready && <video controls preload="none" src={withStudioKey(`${API_BASE_URL}/projects/${edition.id}/video-stream`)} className="mt-3 max-h-80 w-full rounded-lg bg-black" />}
      <div className="mt-3 flex flex-wrap gap-4 text-xs text-cyan-300">
        {edition.status === 'VISUAL_ERROR' && <button disabled={busy} onClick={() => void act(`/${edition.id}/retry`, {})}>Retry saved progress</button>}
        {edition.status === 'COMPLETED' && <button disabled={busy} onClick={() => void act(`/${edition.id}/refresh-render`, {})}>Apply zoom + artwork motion</button>}
        <Link href={`/studio?project=${edition.id}`}>Open edition #{edition.id}</Link>
        {edition.video_ready && <Link href={`/uploads?project=${edition.id}`}>Review / upload</Link>}
      </div>
    </article>)}</div>
  </section>;
}
