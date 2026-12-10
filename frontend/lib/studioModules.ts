import { LayoutDashboard, Search, Layers, Clapperboard, Upload, Clock3, MonitorPlay } from 'lucide-react';

// Add module navigation, page heading and grouping here as the studio grows.
export const STUDIO_MODULES = [
  { id: 'dashboard', href: '/', label: 'Dashboard', icon: LayoutDashboard, group: 'Workspace', detail: 'Your studio overview', description: 'Your movies, projects and publishing workflow in one place.' },
  { id: 'movies', href: '/movies', label: 'Movie Search', icon: Search, group: 'Workspace', detail: 'Browse by year & category', description: 'Select a movie to add it to the automatic processing queue. One movie per Short.' },
  { id: 'queue', href: '/queue', label: 'Processing Queue', icon: Clock3, group: 'Workspace', detail: 'One movie at a time', description: 'Movies process automatically, one at a time.' },
  { id: 'lineups', href: '/lineups', label: 'My Lineups', icon: Layers, group: 'Workspace', detail: 'Saved movie projects', description: 'Open a saved project to continue creating your Short.' },
  { id: 'studio', href: '/studio', label: 'Shorts Studio', icon: Clapperboard, group: 'Creation modules', detail: 'Create and edit your Short', description: 'Trailers, scenes, script, voice, thumbnail and video — step by step.' },
  { id: 'fan-theories', href: '/fan-theories', label: 'Fan Theories', icon: Search, group: 'Creation modules', detail: 'Channel to researched video', description: 'Channel monitoring, fresh research and automatic video production.' },
  { id: 'comedy-shorts', href: '/comedy-shorts', label: 'Comedy Shorts', icon: Clapperboard, group: 'Creation modules', detail: 'Monty × Bunty · two voices', description: 'Two characters, distinct voices and a funny trailer review.' },
  { id: 'long-videos', href: '/long-videos', label: 'Long Videos', icon: MonitorPlay, group: 'Creation modules', detail: 'Plan a 7-movie review', description: 'Plan a seven-movie cinematic review for your channel.' },
  { id: 'uploads', href: '/uploads', label: 'Video Publishing', icon: Upload, group: 'Publishing', detail: 'YouTube & Instagram', description: 'Upload to YouTube and Instagram, choose a cover and schedule your videos.' },
] as const;

export type StudioView = typeof STUDIO_MODULES[number]['id'];
