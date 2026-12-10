"use client";

import { useEffect, useRef, useState } from 'react';
import { API_BASE_URL, withStudioKey } from '@/lib/api';
import type { Project } from '@/lib/types';
import { cancelInstagramReel, connectInstagram, disconnectInstagram, getInstagramAccount, getInstagramJob,
  queueInstagramReel, uploadInstagramCover, type InstagramAccount, type InstagramJob } from '@/lib/instagramApi';

export function InstagramUploadPanel({ project }: { project: Project }) {
  const [account, setAccount] = useState<InstagramAccount | null>(null);
  const [job, setJob] = useState<InstagramJob | null>(null);
  const [caption, setCaption] = useState(() => {
    const script = project.script_data_json;
    const text = script?.youtube_description || script?.youtube_title || project.title;
    return [text, (script?.hashtags || []).filter(tag => !text.includes(tag)).join(' ')].filter(Boolean).join('\n\n').slice(0, 2200);
  });
  const [schedule, setSchedule] = useState('');
  const [shareToFeed, setShareToFeed] = useState(true);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [coverRevision, setCoverRevision] = useState(0);
  const [hasCover, setHasCover] = useState(Boolean(project.thumbnail_path));
  const callbackOrigin = useRef('');
  const popupRef = useRef<Window | null>(null);
  const field = 'w-full rounded-xl border border-white/10 bg-slate-950 p-3 text-sm text-white';
  const button = 'rounded-lg border border-white/15 bg-slate-950 px-4 py-2 text-sm font-semibold text-white disabled:opacity-40';

  useEffect(() => {
    let active = true, pending = false;
    async function refresh() {
      if (pending) return;
      pending = true;
      try {
        const [auth, result] = await Promise.all([getInstagramAccount(), getInstagramJob(project.id)]);
        if (active) { setAccount(auth); setJob(result.job); setLoaded(true); }
      } catch (err) { if (active) setError(err instanceof Error ? err.message : 'Instagram status unavailable'); }
      finally { pending = false; }
    }
    void refresh();
    const timer = setInterval(() => void refresh(), 10000);
    const receive = (event: MessageEvent) => {
      if (event.origin === callbackOrigin.current && event.source === popupRef.current && event.data?.type === 'instagram-connected') void refresh();
    };
    window.addEventListener('message', receive);
    return () => { active = false; clearInterval(timer); window.removeEventListener('message', receive); };
  }, [project.id]);

  async function action(fn: () => Promise<void>) {
    setBusy(true); setError('');
    try { await fn(); } catch (err) { setError(err instanceof Error ? err.message : 'Instagram operation failed'); }
    finally { setBusy(false); }
  }

  async function connect() {
    const popup = window.open('', 'instagram-account-connect', 'width=600,height=760');
    popupRef.current = popup;
    await action(async () => {
      try {
        if (!popup) throw new Error('Allow popups to connect Instagram.');
        const result = await connectInstagram();
        callbackOrigin.current = new URL(result.redirect_uri).origin;
        popup.location.href = result.auth_url;
      } catch (err) { popup?.close(); throw err; }
    });
  }

  const locked = Boolean(job && job.state !== 'CANCELLED');
  const ready = loaded && account?.is_authenticated && account?.media_configured && project.status === 'COMPLETED' && project.final_video_path && !locked;
  const displayedCaption = locked ? job!.caption : caption;
  return <section className="space-y-4 rounded-xl border border-fuchsia-400/25 bg-slate-900 p-4">
    <div><h3 className="font-bold text-white">Instagram Reels · @{account?.expected_username || 'reelybee11'}</h3>
      <p className="mt-1 text-sm text-slate-400">Final video, selected cover aur caption ke saath publish karein ya date/time select karein.</p></div>
    {account?.is_authenticated ? <div className="flex flex-wrap items-center gap-3 text-sm text-slate-300">
      <span>Connected: <strong>@{account.username}</strong></span>
      <button className={button} disabled={busy} onClick={() => void action(async () => { await disconnectInstagram(); setAccount(await getInstagramAccount()); })}>Disconnect</button>
    </div> : <div className="space-y-2 rounded-lg bg-fuchsia-400/5 p-3 text-sm text-slate-300">
      <p>Business/Creator account ko Instagram login se connect karein.</p>
      {account && !account.configured && <p className="text-amber-200">Meta app setup pending: backend/.env mein INSTAGRAM_APP_ID, INSTAGRAM_APP_SECRET aur INSTAGRAM_REDIRECT_URI set karke backend restart karein. Setup: INSTAGRAM_PUBLISHING.md.</p>}
      <button className={button} disabled={busy || !account?.configured} onClick={() => void connect()}>Connect Instagram</button>
    </div>}
    {account && !account.media_configured && <p className="text-sm text-amber-200">Video aur cover ke public HTTPS links ke liye Cloudinary configure karein.</p>}
    <label className="block space-y-2 text-xs text-slate-300">Instagram caption · {displayedCaption.length}/2200
      <textarea className={field} rows={5} maxLength={2200} disabled={busy || locked} value={displayedCaption} onChange={event => setCaption(event.target.value)} />
    </label>
    <div className="flex flex-wrap items-start gap-4">
      <img src={withStudioKey(`${API_BASE_URL}/instagram/${project.id}/cover?v=${coverRevision}`)} alt="Selected Instagram Reel cover" className="h-52 w-32 rounded-lg border border-white/10 bg-slate-950 object-cover" onLoad={() => setHasCover(true)} onError={() => setHasCover(false)} />
      <div className="max-w-md space-y-2 text-sm text-slate-300">
        <p>Reel cover: project thumbnail ya custom image. Image 9:16 mein center crop hogi.</p>
        <label className="block text-xs">Upload custom cover
          <input type="file" accept="image/jpeg,image/png,image/webp" disabled={busy || !loaded || locked} className="mt-2 block w-full text-xs" onChange={event => {
            const file = event.target.files?.[0];
            if (file) void action(async () => { await uploadInstagramCover(project.id, file); setCoverRevision(value => value + 1); });
            event.target.value = '';
          }} />
        </label>
        {!hasCover && <p className="text-amber-200">Cover select ya generate karein.</p>}
        <p className="text-xs text-slate-400">Cover publishing request mein set hogi. Instagram profile par crop/display verify karein.</p>
      </div>
    </div>
    <label className="flex gap-2 text-sm text-slate-300"><input type="checkbox" checked={locked ? job!.share_to_feed !== false : shareToFeed} disabled={busy || locked} onChange={event => setShareToFeed(event.target.checked)} />Share Reel to feed</label>
    <label className="block space-y-2 text-xs text-slate-300">Schedule date &amp; time · India (IST)
      <input type="datetime-local" className={field} value={schedule} disabled={busy || locked} onChange={event => setSchedule(event.target.value)} />
    </label>
    <div className="flex flex-wrap gap-2">
      <button className={button} disabled={busy || !ready || !hasCover} onClick={() => void action(async () => setJob(await queueInstagramReel(project.id, caption, null, shareToFeed)))}>Publish Reel now</button>
      <button className={button} disabled={busy || !ready || !hasCover || !schedule} onClick={() => void action(async () => {
        const when = new Date(`${schedule}+05:30`);
        if (!Number.isFinite(when.getTime()) || when.getTime() <= Date.now()) throw new Error('Future date aur time select karein.');
        setJob(await queueInstagramReel(project.id, caption, when.toISOString(), shareToFeed));
      })}>Schedule Reel</button>
      {job && ['QUEUED', 'MISSED'].includes(job.state) && <button className={button} disabled={busy} onClick={() => void action(async () => { setJob(await cancelInstagramReel(project.id)); setCoverRevision(value => value + 1); })}>Cancel schedule</button>}
      <a className={button} target="_blank" rel="noreferrer" href={`https://www.instagram.com/${account?.expected_username || 'reelybee11'}/`}>Open Instagram profile</a>
    </div>
    {job && <div role="status" className="space-y-1 rounded-lg bg-fuchsia-400/5 p-3 text-sm text-slate-200">
      <p className="font-semibold">{job.state.replaceAll('_', ' ')}</p>
      <p>{job.scheduled ? 'Scheduled in this app' : 'Requested'}: {new Date(job.publish_at).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata' })} IST</p>
      <p>Cover: {job.cover_state.toLowerCase().replaceAll('_', ' ')}{job.media_id ? ` · Media ID: ${job.media_id}` : ''}</p>
      {job.error && <p className="text-amber-200">{job.error}</p>}
    </div>}
    <p className="text-xs text-slate-400">Scheduled publishing ke liye backend aur internet chalu rakhein. Processing delay ho sakta hai. 15 minute se zyada late schedule hold hogi; preparation time se 10 minute pehle shuru hoti hai.</p>
    {busy && <p className="text-xs text-fuchsia-200">Working…</p>}
    {error && <p role="alert" className="text-sm text-rose-300">{error}</p>}
  </section>;
}
