import { StudioApp } from '@/components/StudioApp';
import { YouTubeOAuthCallback } from '@/components/YouTubeOAuthCallback';

export const metadata = { title: 'Dashboard | Movie Studio' };
export default function DashboardPage() { return <><YouTubeOAuthCallback /><StudioApp view="dashboard" /></>; }
