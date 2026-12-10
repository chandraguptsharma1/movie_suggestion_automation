import { API_BASE_URL } from './api';

export interface InstagramAccount {
  configured: boolean; is_authenticated: boolean; expected_username: string;
  username?: string; expires_at?: number; media_configured: boolean;
}
export interface InstagramJob {
  project_id: number; state: string; caption: string; publish_at: string; scheduled: boolean;
  username: string; media_id?: string; container_id?: string; cover_state: string; error?: string;
  share_to_feed: boolean;
}
async function request<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch(`${API_BASE_URL}/instagram${path}`, {
    method: body === undefined ? 'GET' : 'POST', cache: 'no-store', signal: AbortSignal.timeout(90000),
    headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Instagram request failed');
  return data;
}
export const getInstagramAccount = () => request<InstagramAccount>('/account');
export const connectInstagram = () => request<{auth_url: string; redirect_uri: string}>('/oauth/start', {});
export const disconnectInstagram = () => request('/oauth/disconnect', {});
export const getInstagramJob = (id: number) => request<{job: InstagramJob | null}>(`/${id}`);
export const queueInstagramReel = (id: number, caption: string, publish_at: string | null, share_to_feed: boolean) =>
  request<InstagramJob>(`/${id}`, { caption, publish_at, share_to_feed });
export const cancelInstagramReel = (id: number) => request<InstagramJob>(`/${id}/cancel`, {});
export async function uploadInstagramCover(id: number, file: File) {
  const body = new FormData(); body.append('file', file);
  const response = await fetch(`${API_BASE_URL}/instagram/${id}/cover`, { method: 'POST', body, signal: AbortSignal.timeout(30000) });
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Cover upload failed');
}
