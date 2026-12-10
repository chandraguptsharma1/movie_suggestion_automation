"use client";

import { useEffect, useRef, useState } from 'react';
import { API_BASE_URL, withStudioKey } from '@/lib/api';

type Character = 'monty' | 'bunty';
type Speaker = { id: Character; name: string; provider: 'sarvam' | 'cartesia'; voice_id: string; pace: number };
type Turn = { speaker: Character; text: string; pause_after: number; source_start: number | null };
type Plan = { title: string; movie_title: string; trailer_url: string; source_project_id: number | null; speakers: Speaker[]; turns: Turn[]; include_bgm: boolean };
type Job = { id: number; title: string; status: string; notes: string; progress_percent: number; voice_data_json?: { duration_seconds?: number }; script_data_json: { comedy_plan: Plan } };

async function call<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const response = await fetch(`${API_BASE_URL}/comedy-shorts${path}`, { method, headers: { 'Content-Type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body) });
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail));
  return data;
}

const input = 'w-full rounded-xl border border-white/10 bg-slate-950 px-3 py-2.5 text-sm text-slate-100 focus:border-amber-400 focus:outline-none disabled:opacity-50';
const busyStatus = (job: Job | null) => !!job && ['COMEDY_QUEUED', 'COMEDY_RENDERING'].includes(job.status);

export function ComedyShortsStudio() {
  const [plan, setPlan] = useState<Plan | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [error, setError] = useState('');
  const [working, setWorking] = useState(false);
  const [dirty, setDirty] = useState(false);
  const selection = useRef<number | null>(null);
  const rendering = busyStatus(job);
  const locked = working || rendering;

  useEffect(() => {
    let live = true;
    Promise.all([call<Plan>('/preset'), call<Job[]>('')]).then(([preset, saved]) => {
      if (!live) return;
      setJobs(saved);
      if (saved.length) { setJob(saved[0]); setPlan(saved[0].script_data_json.comedy_plan); selection.current = saved[0].id; }
      else setPlan(preset);
    }).catch(e => { if (live) setError(e.message); });
    return () => { live = false; };
  }, []);

  useEffect(() => {
    if (!rendering || !job) return;
    let live = true;
    const id = job.id;
    const timer = setInterval(() => {
      call<Job>(`/${id}`).then(next => {
        if (!live || selection.current !== id) return;
        setJob(next);
        setJobs(previous => previous.map(j => j.id === id ? next : j));
      }).catch(e => { if (live) setError(e.message); });
    }, 2500);
    return () => { live = false; clearInterval(timer); };
  }, [rendering, job?.id]);

  function edit(next: Plan) { setPlan(next); setDirty(true); }
  function editTurn(index: number, changes: Partial<Turn>) {
    if (plan) edit({ ...plan, turns: plan.turns.map((t, i) => i === index ? { ...t, ...changes } : t) });
  }
  function editSpeaker(index: number, changes: Partial<Speaker>) {
    if (plan) edit({ ...plan, speakers: plan.speakers.map((s, i) => i === index ? { ...s, ...changes } : s) });
  }
  async function save(render: boolean) {
    if (!plan) return;
    setError(''); setWorking(true);
    try {
      let saved = job ? await call<Job>(`/${job.id}`, 'PUT', plan) : await call<Job>('', 'POST', plan);
      selection.current = saved.id; setJob(saved); setDirty(false);
      if (render) saved = await call<Job>(`/${saved.id}/render`, 'POST');
      setJob(saved);
      setJobs(previous => [saved, ...previous.filter(j => j.id !== saved.id)]);
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not save the Short.'); }
    finally { setWorking(false); }
  }
  async function newPreset() {
    setWorking(true); setError('');
    try { setPlan(await call<Plan>('/preset')); setJob(null); selection.current = null; setDirty(true); }
    catch (e) { setError(e instanceof Error ? e.message : 'Could not load preset.'); }
    finally { setWorking(false); }
  }

  const words = plan?.turns.reduce((sum, t) => sum + t.text.trim().split(/\s+/).filter(Boolean).length, 0) ?? 0;
  return <div className="space-y-6">
    <div className="rounded-2xl border border-amber-300/20 bg-gradient-to-br from-amber-500/10 via-slate-900 to-slate-950 p-5 sm:p-7">
      <p className="text-xs font-bold uppercase tracking-[.2em] text-amber-300">Monty × Bunty</p>
      <h2 className="mt-2 text-2xl font-bold text-white">Two friends. Two voices. One Short.</h2>
      <p className="mt-2 max-w-2xl text-sm leading-relaxed text-slate-400">A fan brings the hype. His friend brings the punchlines. Edit each line, choose distinct voices, then render trailer clips with Hindi captions and speaker labels.</p>
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <button disabled={locked} onClick={newPreset} className="rounded-xl border border-amber-300/30 px-4 py-2 text-xs font-bold text-amber-200 disabled:opacity-40">New Doomsday Short</button>
        <select aria-label="Saved comedy Short" disabled={locked || dirty} value={job?.id ?? ''} onChange={e => {
          const next = jobs.find(j => j.id === Number(e.target.value));
          if (next) { selection.current = next.id; setJob(next); setPlan(next.script_data_json.comedy_plan); setDirty(false); setError(''); }
        }} className="max-w-full rounded-xl border border-white/10 bg-slate-950 px-3 py-2 text-xs text-slate-200 disabled:opacity-50">
          <option value="" disabled>Choose saved Short</option>
          {jobs.map(j => <option key={j.id} value={j.id}>#{j.id} · {j.title}</option>)}
        </select>
        <span className="text-xs text-slate-400">9:16 · {words} words · target 75–110s</span>
      </div>
    </div>

    {error && <p role="alert" className="rounded-xl border border-red-400/30 bg-red-950/30 p-4 text-sm text-red-200">{error}</p>}
    {!plan ? <p role="status" className="text-sm text-slate-400">Loading comedy studio…</p> : <>
      <fieldset disabled={locked} className="grid gap-5 rounded-2xl border border-white/10 bg-slate-900/50 p-5 md:grid-cols-2">
        <label className="space-y-2 text-xs text-slate-400">Short title<input className={input} value={plan.title} onChange={e => edit({ ...plan, title: e.target.value })} /></label>
        <label className="space-y-2 text-xs text-slate-400">Movie title<input className={input} value={plan.movie_title} onChange={e => edit({ ...plan, movie_title: e.target.value })} /></label>
        <label className="space-y-2 text-xs text-slate-400">Official YouTube trailer URL<input className={input} value={plan.trailer_url} onChange={e => edit({ ...plan, trailer_url: e.target.value })} /></label>
        <label className="space-y-2 text-xs text-slate-400">Or use trailer clips from project ID<input type="number" min="1" placeholder="Optional" className={input} value={plan.source_project_id ?? ''} onChange={e => edit({ ...plan, source_project_id: e.target.value ? Number(e.target.value) : null })} /></label>
      </fieldset>

      <fieldset disabled={locked} className="grid gap-4 md:grid-cols-2">
        {plan.speakers.map((s, i) => <div key={s.id} className={`space-y-3 rounded-2xl border p-5 ${i === 0 ? 'border-amber-400/20 bg-amber-400/5' : 'border-cyan-400/20 bg-cyan-400/5'}`}>
          <div className="flex items-center gap-3"><span className={`flex h-10 w-10 items-center justify-center rounded-full text-lg font-bold ${i === 0 ? 'bg-amber-300 text-slate-950' : 'bg-cyan-300 text-slate-950'}`}>{s.name.slice(0, 1)}</span><div><p className="text-sm font-bold text-white">{s.name}</p><p className="text-xs text-slate-400">{i === 0 ? 'The excited fan' : 'The practical friend'}</p></div></div>
          <label className="block space-y-1 text-xs text-slate-400">Character name<input className={input} value={s.name} onChange={e => editSpeaker(i, { name: e.target.value })} /></label>
          <label className="block space-y-1 text-xs text-slate-400">Voice provider<select className={input} value={s.provider} onChange={e => editSpeaker(i, { provider: e.target.value as Speaker['provider'], voice_id: e.target.value === 'sarvam' ? (i === 0 ? 'vipul_hi_social' : 'aditya_hi_conversational') : '' })}><option value="sarvam">Sarvam Hindi</option><option value="cartesia">Cartesia</option></select></label>
          <label className="block space-y-1 text-xs text-slate-400">Voice ID<input className={input} value={s.voice_id} onChange={e => editSpeaker(i, { voice_id: e.target.value })} /></label>
          <label className="block space-y-1 text-xs text-slate-400">Delivery speed · {s.pace.toFixed(2)}×<input type="range" min="0.8" max="1.3" step="0.01" value={s.pace} onChange={e => editSpeaker(i, { pace: Number(e.target.value) })} className="w-full accent-amber-300" /></label>
        </div>)}
      </fieldset>

      <fieldset disabled={locked} className="space-y-3">
        <div className="flex items-center justify-between"><h3 className="text-base font-bold text-white">The conversation</h3><span className="text-xs text-slate-500">{plan.turns.length} turns · 100–260 words</span></div>
        {plan.turns.map((turn, index) => <div key={index} className="rounded-xl border border-white/10 bg-slate-900/60 p-4">
          <div className="mb-3 flex flex-wrap items-center gap-3">
            <span className="text-xs text-slate-500">{String(index + 1).padStart(2, '0')}</span>
            <select aria-label={`Speaker for dialogue ${index + 1}`} className={`rounded-lg bg-slate-950 px-3 py-1.5 text-xs font-bold ${turn.speaker === 'monty' ? 'text-amber-300' : 'text-cyan-300'}`} value={turn.speaker} onChange={e => editTurn(index, { speaker: e.target.value as Character })}>{plan.speakers.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
            <label className="text-xs text-slate-400">Pause <input aria-label={`Pause after dialogue ${index + 1}`} className="w-16 rounded bg-slate-950 px-2 py-1" type="number" min="0" max="0.8" step="0.05" value={turn.pause_after} onChange={e => editTurn(index, { pause_after: Number(e.target.value) })} /> s</label>
            <label className="text-xs text-slate-400">Trailer start <input aria-label={`Trailer start for dialogue ${index + 1}`} className="w-20 rounded bg-slate-950 px-2 py-1" type="number" min="0" step="0.1" placeholder="Auto" value={turn.source_start ?? ''} onChange={e => editTurn(index, { source_start: e.target.value ? Number(e.target.value) : null })} /> s</label>
            <button disabled={plan.turns.length <= 4} onClick={() => edit({ ...plan, turns: plan.turns.filter((_, i) => i !== index) })} className="ml-auto text-xs text-slate-500 hover:text-red-300 disabled:opacity-30">Remove</button>
          </div>
          <textarea aria-label={`Dialogue ${index + 1}`} rows={2} className={`${input} leading-relaxed`} value={turn.text} onChange={e => editTurn(index, { text: e.target.value })} />
        </div>)}
        <button disabled={plan.turns.length >= 32} onClick={() => edit({ ...plan, turns: [...plan.turns, { speaker: plan.turns.at(-1)?.speaker === 'monty' ? 'bunty' : 'monty', text: '', pause_after: .2, source_start: null }] })} className="rounded-xl border border-white/10 px-4 py-2 text-xs text-slate-300 disabled:opacity-40">+ Add dialogue</button>
      </fieldset>

      <div className="flex flex-wrap items-center gap-4 rounded-2xl border border-white/10 bg-slate-900/60 p-5">
        <label className="flex items-center gap-2 text-xs text-slate-300"><input type="checkbox" disabled={locked} checked={plan.include_bgm} onChange={e => edit({ ...plan, include_bgm: e.target.checked })} /> Quiet background music</label>
        <button disabled={locked} onClick={() => save(false)} className="rounded-xl border border-white/10 px-5 py-3 text-sm font-semibold text-slate-200 disabled:opacity-40">Save script</button>
        <button disabled={locked || words < 100 || words > 260} onClick={() => save(true)} className="rounded-xl bg-amber-300 px-5 py-3 text-sm font-bold text-slate-950 disabled:opacity-40">{rendering ? 'Creating your Short…' : working ? 'Saving…' : 'Render dual-voice Short'}</button>
        {dirty && <span className="text-xs text-amber-200">Unsaved changes</span>}
      </div>
      {job && <div role="status" className="space-y-3 rounded-2xl border border-white/10 p-5">
        <div className="flex items-center justify-between text-sm"><span className="font-bold text-white">#{job.id} · {job.status.replaceAll('_', ' ')}</span><span className="text-amber-300">{job.progress_percent}%</span></div>
        <div className="h-1.5 overflow-hidden rounded-full bg-slate-800"><div className="h-full bg-amber-300 transition-all" style={{ width: `${job.progress_percent}%` }} /></div>
        <p className="text-xs text-slate-400">{job.notes}</p>
        {job.voice_data_json?.duration_seconds && <p className="text-xs text-slate-400">Measured voice duration: {job.voice_data_json.duration_seconds.toFixed(1)} seconds</p>}
        {job.status === 'COMEDY_READY' && !dirty && <div className="flex flex-col items-start gap-4 sm:flex-row">
          <video key={job.id + job.status} controls preload="metadata" className="max-h-[650px] w-full max-w-[330px] rounded-xl bg-black" src={withStudioKey(`${API_BASE_URL}/comedy-shorts/${job.id}/video`)} />
          <a href={withStudioKey(`${API_BASE_URL}/comedy-shorts/${job.id}/video`)} className="rounded-xl bg-emerald-400 px-5 py-3 text-sm font-bold text-slate-950">Download MP4</a>
        </div>}
      </div>}
      <p className="text-xs leading-relaxed text-slate-500">Audio switches between two real voice IDs. Visuals are trailer excerpts with speaker labels; no lip-synced character animation. Caption phrase timing is estimated inside each measured voice turn. This module creates a local export.</p>
    </>}
  </div>;
}
