"use client";

import { useEffect, useRef, useState } from 'react';
import { API_BASE_URL } from '@/lib/api';

/** Handle the already-registered localhost frontend OAuth callback URI. */
export function YouTubeOAuthCallback() {
  const started = useRef(false);
  const [message, setMessage] = useState('');
  useEffect(() => {
    const query = new URLSearchParams(window.location.search);
    const code = query.get('code'), state = query.get('state');
    if (!code || !state || started.current) return;
    started.current = true;
    // Keep one-time authorization data out of subsequent navigation/referrers.
    window.history.replaceState({}, '', window.location.pathname);
    setMessage('Completing YouTube connection…');
    void (async () => {
      try {
        const response = await fetch(`${API_BASE_URL}/youtube/oauth/complete`, {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ code, state }), cache: 'no-store',
        });
        const result = await response.json();
        if (!response.ok || !result.connected) throw new Error(result.detail || 'Connection failed. Start Connect YouTube again.');
        setMessage('YouTube connected. Return to Video Publishing.');
        if (window.opener) {
          window.opener.postMessage({ type: 'youtube-connected' }, result.origin);
          window.close();
        }
      } catch (error) {
        setMessage(error instanceof Error ? error.message : 'Connection failed. Start Connect YouTube again.');
      }
    })();
  }, []);
  return message ? <p role="status" className="m-4 rounded-xl bg-slate-900 p-4 text-white">{message}</p> : null;
}
