# Comedy Shorts

Open `/comedy-shorts` from the studio sidebar. The Doomsday preset contains original Hindi Monty–Bunty banter, two distinct Sarvam voices, and reviewed positions in the official final trailer. Edit the movie, trailer URL, character names, voice IDs, delivery speed, dialogue and punchline pauses. For a different trailer, clear or replace the preset's source positions. A source project ID takes precedence over the URL and reuses its available clips.

Save the script or render a separate comedy project. This module exports a vertical 1080×1920 MP4 with trailer footage, speaker badges, Hindi phrase captions and optional quiet background music. It does not generate talking avatars. Preview and download are available in the module. Publishing is separate.

Default voices: Monty `vipul_hi_social`, Bunty `aditya_hi_conversational`, using the configured Sarvam model/key. Cartesia is also supported: select Cartesia and enter a different real voice ID for each character. The standard single-voice pipeline is unchanged. This module calls independent provider instances with explicit voice IDs and rejects identical resolved voices; it never falls back silently to one narrator.

Plans contain 100–260 spoken words. Rendered audio must be longer than 60 seconds and at most 175 seconds. Duration is measured after generating each turn, including its configured pause. Phrase captions have estimated timings within each measured turn, not word alignment. Clip cuts illustrate the conversation; source start positions are editable and do not imply automatic scene understanding.

Routes: `GET /api/comedy-shorts/preset`, `GET/POST /api/comedy-shorts`, `GET/PUT /api/comedy-shorts/{id}`, `POST /api/comedy-shorts/{id}/render`, `GET /api/comedy-shorts/{id}/video`.

Run one backend process (the existing default). The bounded background executor serializes comedy jobs; duplicate render requests reuse the active job and editing is disabled until it finishes. After restart, interrupted jobs become retryable errors. Hashed per-turn audio caches include the text, explicit provider, model, voice, speed and credential revision. Metadata stores no credentials. Changing a source URL invalidates old source selection. The module uses the existing project database without schema changes.

Artifacts: `backend/storage/final_videos/project_<id>/comedy/` contains the script, voice turns, joined audio, measured turn timeline and ASS captions. The final MP4 is `comedy_short.mp4` in the parent project folder.

Validation: `venv/Scripts/python.exe -m pytest tests/test_comedy_shorts.py` inside `backend`, and `npx.cmd tsc --noEmit` inside `frontend`.
