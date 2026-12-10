"use client";

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { API_BASE_URL } from '@/lib/api';
import { VisualEditionsPanel } from '@/components/VisualEditionsPanel';

type Config = { name: string; source_mode: 'youtube' | 'hollywood'; channel_url: string; topic_focus: string; playlist_title: string; interval_hours: number; freshness_days: number; enabled: boolean; auto_upload: boolean; auto_visuals: boolean; editing_style: 'cinematic' | 'chapter_evidence'; artwork_count: number; music_source_project_id: number | null };
type Automation = { id: number; config: Config; message: string; playlist_id: string | null; next_scan: number };
type Job = { id: number; source_title: string; source_id: string; state: string; error: string; project_id: number | null; data: { output_project_id?: number; visual_project_id?: number; visual_progress?: number; step?: string; retry_at?: number; blocked_provider?: string; footage_title?: string; optional_clips_found?: number; blocked_stage?: string; plan?: { topic: string; full_script: string; published_date: string; comic_reference?: string }; sources?: { url: string; title: string }[]; video_id?: string } };
type Overview = { automations: Automation[]; jobs: Job[]; gemini?: { configured_keys: number; automatic_failover: boolean }; research?: { provider: string } };
const defaults: Config = { name: 'Hollywood Fan Theories', source_mode: 'hollywood', channel_url: '', topic_focus: '', playlist_title: 'Fan Theories | Hindi', interval_hours: 24, freshness_days: 14, enabled: true, auto_upload: true, auto_visuals: true, editing_style: 'chapter_evidence', artwork_count: 2, music_source_project_id: null };
function isVideoSource(value: string) {
  try { const url = new URL(value); return url.hostname === 'youtu.be' || url.pathname === '/watch' || /^\/(shorts|live)\//.test(url.pathname); } catch { return false; }
}
async function api(path = '', body?: unknown, method = 'GET'): Promise<any> {
  const res = await fetch(`${API_BASE_URL}/fan-theories${path}`, { method, headers: { 'Content-Type': 'application/json' }, ...(body !== undefined ? { body: JSON.stringify(body) } : {}) });
  const data = await res.json();
  if (!res.ok) {
    const detail = data.detail;
    const message = typeof detail === 'string' ? detail : Array.isArray(detail)
      ? detail.map((issue: { loc?: string[]; msg?: string }) => {
          const field = issue.loc?.at(-1) === 'channel_url' ? 'YouTube source' : issue.loc?.at(-1)?.replaceAll('_', ' ');
          return `${field ? `${field}: ` : ''}${(issue.msg || 'Invalid value').replace(/^Value error, /, '')}`;
        }).join(' ')
      : 'Request failed. Please try again.';
    throw new Error(message);
  }
  return data;
}

export function FanTheoryStudio() {
  const [overview, setOverview] = useState<Overview>({ automations: [], jobs: [] });
  const [form, setForm] = useState<Config>(defaults);
  const [editing, setEditing] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [loaded, setLoaded] = useState(false);
  const refresh = useCallback(async () => { setOverview(await api()); setLoaded(true); }, []);
  useEffect(() => {
    let active = true;
    const poll = async () => { try { const data = await api(); if (active) { setOverview(data); setLoaded(true); } } catch (err) { if (active) setError((err as Error).message); } };
    void poll(); const timer = setInterval(poll, 6000);
    return () => { active = false; clearInterval(timer); };
  }, []);
  async function act(action: () => Promise<unknown>) {
    setBusy(true); setError('');
    try { await action(); await refresh(); } catch (err) { setError((err as Error).message); } finally { setBusy(false); }
  }
  const field = 'mt-1 w-full rounded-lg border border-white/10 bg-slate-950 p-2.5 text-sm text-white';
  return <div className="space-y-6">
    <div className="rounded-2xl border border-violet-400/20 bg-violet-500/5 p-5">
      <p className="text-xs font-semibold uppercase tracking-widest text-violet-300">Fan theory automation</p>
      <h2 className="mt-2 text-xl font-bold text-white">Discover movie theories and turn them into Shorts</h2>
      <p className="mt-2 max-w-3xl text-sm leading-6 text-slate-400">Find fresh Hollywood movie topics automatically or follow a YouTube source. The studio writes original Hindi narration, matches official footage to the script and uses reviewed concept artwork where it helps explain the theory.</p>
      <p className="mt-4 text-xs leading-5 text-amber-200/80">Runs while the backend is on. Uploads and the new playlist start private. Review copyright checks in Video Publishing before scheduling a public release.</p>
      {overview.gemini && <p className="mt-3 text-xs text-violet-300">Gemini: {overview.gemini.configured_keys} {overview.gemini.configured_keys === 1 ? 'key' : 'keys'} configured · Automatic key failover enabled</p>}
      {overview.research && <p className="mt-2 text-xs text-emerald-300">Internet research: {overview.research.provider === 'tavily' ? 'Tavily Search' : 'Gemini Google Search'}</p>}
      <details className="mt-3 text-xs text-slate-400"><summary className="cursor-pointer">Add multiple Gemini keys</summary><p className="mt-2 leading-5">In backend/.env, set GEMINI_API_KEYS=key1,key2,key3 or add GEMINI_API_KEY_2 and GEMINI_API_KEY_3. Changes load on the next request. Keys stay on the backend. Keys from the same Google project share that project&apos;s quota.</p></details>
    </div>
    {error && <div role="alert" className="rounded-xl border border-red-400/20 bg-red-400/10 p-3 text-sm text-red-200">{error}</div>}
    <VisualEditionsPanel sources={overview.jobs.filter(job => job.project_id && job.data.plan).map(job => ({ id: job.project_id!, title: job.data.plan!.topic }))} />
    <div className="grid items-start gap-5 xl:grid-cols-[360px_1fr]">
      <form onSubmit={e => { e.preventDefault(); void act(async () => { await api(editing ? `/automations/${editing}` : '/automations', form, editing ? 'PUT' : 'POST'); setForm(defaults); setEditing(null); }); }} className="space-y-4 rounded-2xl border border-white/10 bg-slate-900/60 p-5">
        <h3 className="font-semibold text-white">{editing ? 'Edit automation' : 'New automation'}</h3>
        <label className="block text-xs text-slate-400">Automation name<input required maxLength={100} value={form.name} onChange={e => setForm({ ...form, name: e.target.value })} className={field} placeholder="Marvel fan theories" /></label>
        <label className="block text-xs text-slate-400">Topic source
          <select value={form.source_mode} onChange={e => setForm({ ...form, source_mode: e.target.value as Config['source_mode'], channel_url: '' })} className={field}>
            <option value="hollywood">Discover Hollywood movies</option>
            <option value="youtube">YouTube channel or video</option>
          </select>
        </label>
        {form.source_mode === 'youtube' && <label className="block text-xs text-slate-400">YouTube channel or video link<input required type="url" value={form.channel_url} onChange={e => { setForm({ ...form, channel_url: e.target.value }); setError(''); }} className={field} placeholder="Channel, youtu.be, watch or Shorts link" /></label>}
        <label className="block text-xs text-slate-400">Topic focus (optional)<input maxLength={160} value={form.topic_focus} onChange={e => setForm({ ...form, topic_focus: e.target.value })} className={field} placeholder="Kang, Doctor Doom" /></label>
        <label className="block text-xs text-slate-400">Destination playlist<input required maxLength={100} value={form.playlist_title} onChange={e => setForm({ ...form, playlist_title: e.target.value })} className={field} /></label>
        <div className="grid grid-cols-2 gap-3">
          <label className="text-xs text-slate-400">Check every (hours)<input required type="number" min={1} max={168} value={form.interval_hours} onChange={e => setForm({ ...form, interval_hours: Number(e.target.value) })} className={field} /></label>
          <label className="text-xs text-slate-400">Research age (days)<input required type="number" min={1} max={90} value={form.freshness_days} onChange={e => setForm({ ...form, freshness_days: Number(e.target.value) })} className={field} /></label>
        </div>
        <label className="flex items-center gap-2 text-sm text-slate-300"><input type="checkbox" checked={form.enabled} onChange={e => setForm({ ...form, enabled: e.target.checked })} /> Monitor automatically</label>
        <label className="flex items-center gap-2 text-sm text-slate-300"><input type="checkbox" checked={form.auto_upload} onChange={e => setForm({ ...form, auto_upload: e.target.checked })} /> Upload privately and add to playlist</label>
        <label className="block text-xs text-slate-400">Editing style
          <select value={form.editing_style} onChange={e => {
            const editing_style = e.target.value as Config['editing_style'];
            setForm({ ...form, editing_style, auto_visuals: editing_style === 'chapter_evidence' || form.auto_visuals });
          }} className={field}>
            <option value="chapter_evidence">Chapters and full-screen clues</option>
            <option value="cinematic">Cinematic</option>
          </select>
        </label>
        <label className="flex items-center gap-2 text-sm text-slate-300"><input type="checkbox" disabled={form.editing_style === 'chapter_evidence'} checked={form.auto_visuals} onChange={e => setForm({ ...form, auto_visuals: e.target.checked })} /> Automatically create visual edition</label>
        {form.auto_visuals && <label className="block text-xs text-slate-400">{form.source_mode === 'hollywood' ? 'Maximum concept artwork inserts' : 'Concept artwork inserts'}<select value={form.artwork_count} onChange={e => setForm({ ...form, artwork_count: Number(e.target.value) })} className={field}><option value={2}>2 artworks with local animation</option><option value={1}>1 artwork with local animation</option><option value={0}>Footage only</option></select></label>}
        <label className="block text-xs text-slate-400">Reuse background music from<select value={form.music_source_project_id ?? ''} onChange={e => setForm({ ...form, music_source_project_id: e.target.value ? Number(e.target.value) : null })} className={field}><option value="">Use the project's saved music</option>{overview.jobs.filter(job => job.project_id).map(job => <option key={job.id} value={job.project_id!}>#{job.project_id} · {job.data.plan?.topic || job.source_title}</option>)}</select></label>
        <p className="text-xs leading-5 text-slate-500">Channel links select one new topic per check. Video links use that specific video once. Gemini API and TMDB must be configured; connect your destination channel in <Link href="/uploads" className="text-violet-300 underline">Video Publishing</Link>.</p>
        <button disabled={busy} className="w-full rounded-lg bg-violet-500 px-4 py-2.5 text-sm font-semibold text-white disabled:opacity-50">{busy ? 'Saving…' : editing ? 'Save changes' : 'Start automation'}</button>
        {editing && <button type="button" onClick={() => { setEditing(null); setForm(defaults); }} className="text-xs text-slate-400">Cancel edit</button>}
      </form>
      <div className="space-y-5">
        <section className="rounded-2xl border border-white/10 p-5">
          <h3 className="font-semibold text-white">Source automations</h3>
          {!loaded ? <p role="status" className="mt-4 text-sm text-slate-500">Loading automations…</p> : !overview.automations.length && <p className="mt-4 text-sm text-slate-500">Add a channel to start your first fan theory workflow.</p>}
          {overview.automations.map(a => <div key={a.id} className="mt-4 rounded-xl border border-white/10 bg-slate-950/50 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2"><h4 className="font-medium text-white">{a.config.name}</h4><span className={`text-xs ${a.config.enabled ? 'text-emerald-300' : 'text-slate-500'}`}>{a.config.enabled ? 'Monitoring' : 'Paused'}</span></div>
            {a.config.source_mode === 'hollywood' ? <p className="mt-1 text-xs text-violet-300">Independent Hollywood movie discovery</p> : <a href={a.config.channel_url} target="_blank" rel="noreferrer" className="mt-1 block break-all text-xs text-violet-300">{a.config.channel_url}</a>}
            <p className="mt-2 text-xs text-slate-400">{isVideoSource(a.config.channel_url) ? 'Single video' : `Every ${a.config.interval_hours}h`} · Last {a.config.freshness_days} days · {a.config.auto_upload ? 'Private upload' : 'Render only'}</p>
            <p className="mt-1 text-xs text-cyan-300">{a.config.editing_style === 'chapter_evidence' ? 'Chapters and full-screen clues' : a.config.auto_visuals ? 'Cinematic visual edition' : 'Standard trailer render'}</p>
            <p className="mt-2 text-xs text-slate-500">{a.message || 'Waiting for the first channel check.'}</p>
            {a.playlist_id && <a href={`https://www.youtube.com/playlist?list=${a.playlist_id}`} target="_blank" rel="noreferrer" className="mt-2 block text-xs text-violet-300">Open playlist ↗</a>}
            <div className="mt-3 flex flex-wrap gap-4 text-xs text-slate-300">
              <button disabled={busy} onClick={() => { setEditing(a.id); setForm(a.config); }}>Edit</button>
              <button disabled={busy} onClick={() => void act(() => api(`/automations/${a.id}`, { ...a.config, enabled: !a.config.enabled }, 'PUT'))}>{a.config.enabled ? 'Pause' : 'Resume'}</button>
              <button disabled={busy || !a.config.enabled} onClick={() => void act(() => api(`/automations/${a.id}/scan`, {}, 'POST'))}>Check now</button>
            </div>
          </div>)}
        </section>
        <section className="rounded-2xl border border-white/10 p-5">
          <h3 className="font-semibold text-white">Production activity</h3>
          {!overview.jobs.length && <p className="mt-4 text-sm text-slate-500">Research, audio, render and upload progress will appear here.</p>}
          {overview.jobs.map(job => <article key={job.id} className="mt-4 rounded-xl border border-white/10 p-4">
            <div className="flex flex-wrap justify-between gap-2"><h4 className="text-sm font-medium text-white">{job.data.plan?.topic || job.source_title}</h4><span role="status" className="text-xs text-violet-300">{job.state.replaceAll('_', ' ')}</span></div>
            {job.source_id.startsWith('hollywood-') ? <p className="mt-2 text-xs text-slate-500">Discovered through Hollywood movie research</p> : <a href={`https://www.youtube.com/watch?v=${job.source_id}`} target="_blank" rel="noreferrer" className="mt-2 block text-xs text-slate-500">Topic inspiration: {job.source_title}</a>}
            {job.error && <p className="mt-2 text-xs text-red-300">{job.error}</p>}
            {job.state === 'WAITING_VISUAL' && <p className="mt-2 text-xs text-cyan-300">Visual edition #{job.data.visual_project_id}: {job.data.visual_progress || 0}% · {job.data.step}</p>}
            {job.state === 'WAITING_YOUTUBE' && <p className="mt-2 text-xs text-amber-200">Video is ready. Connect YouTube in Video Publishing; automation checks every minute and resumes the upload.</p>}
            {job.state.startsWith('WAITING_') && job.data.retry_at && <p className="mt-2 text-xs text-amber-200">Next automatic retry: {new Date(job.data.retry_at * 1000).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata' })} IST{job.data.blocked_stage ? ` · Stage: ${job.data.blocked_stage.replaceAll('_', ' ')}` : ''}</p>}
            {job.state === 'WAITING_QUOTA' && <a href={job.data.blocked_provider === 'Tavily' ? 'https://app.tavily.com' : job.data.blocked_provider === 'OpenRouter' ? 'https://openrouter.ai/activity' : 'https://aistudio.google.com/rate-limit'} target="_blank" rel="noreferrer" className="mt-2 block text-xs text-violet-300 underline">{job.data.blocked_provider === 'Tavily' ? 'Check Tavily credits and usage' : job.data.blocked_provider === 'OpenRouter' ? 'Check OpenRouter usage and limits' : 'Check Gemini project quota in AI Studio'} ↗</a>}
            {job.data.footage_title && <p className="mt-2 text-xs text-slate-400">Official footage: {job.data.footage_title}{job.data.optional_clips_found != null && ` · ${job.data.optional_clips_found} extra clips found in catalog`}</p>}
            {job.data.plan?.comic_reference && <p className="mt-2 text-xs text-slate-400">Comic reference: {job.data.plan.comic_reference}</p>}
            {job.data.plan && <details className="mt-3 text-xs text-slate-400"><summary className="cursor-pointer">Research and Hindi script · source date {job.data.plan.published_date}</summary><p className="mt-3 whitespace-pre-wrap leading-6">{job.data.plan.full_script}</p><ul className="mt-3 space-y-2">{job.data.sources?.map(s => <li key={s.url}><a href={s.url} target="_blank" rel="noreferrer" className="break-all text-violet-300 underline">{s.title || s.url}</a></li>)}</ul></details>}
            <div className="mt-3 flex flex-wrap gap-4 text-xs text-violet-300">
              {['FAILED', 'WAITING_QUOTA', 'WAITING_PROVIDER', 'WAITING_YOUTUBE'].includes(job.state) && <button disabled={busy} onClick={() => void act(() => api(`/jobs/${job.id}/retry`, {}, 'POST'))}>{job.state === 'FAILED' ? 'Retry from saved progress' : 'Retry now'}</button>}
              {job.project_id && <Link href={`/studio?project=${job.data.output_project_id || job.project_id}`}>Open output project</Link>}
              {job.project_id && <Link href={`/uploads?project=${job.data.output_project_id || job.project_id}`}>Connect / publish</Link>}
              {job.data.video_id && <a href={`https://www.youtube.com/watch?v=${job.data.video_id}`} target="_blank" rel="noreferrer">Watch upload ↗</a>}
            </div>
          </article>)}
        </section>
      </div>
    </div>
  </div>;
}
