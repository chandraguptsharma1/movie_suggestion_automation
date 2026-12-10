# Cloudinary video backup and resource retention

After a confirmed YouTube upload, the backend waits 10 minutes, then backs up the exact uploaded MP4 to Cloudinary. Uploads use 20 MB chunks and a deterministic ID containing the YouTube ID and SHA-256, so retries reuse the same asset. This does not upload a second video to YouTube or alter publishing/copyright decisions.

The SQLite `media_archives` table saves the Cloudinary URL, asset/public ID, hash, byte size, YouTube URL, movie details, review metadata and timestamps. `projects.archive_json` contains the summary. New uploads capture their movie/review details when the YouTube upload starts. Existing uploads use the project's current details.

The worker downloads the original Cloudinary video and compares its full SHA-256 and size before marking the backup complete. At least 48 hours after upload, it verifies the remote bytes again before cleanup. A missing/changed render, active upload/render, unavailable Cloudinary asset or failed verification keeps local resources. Retries run after 15 minutes. The SQLite state and cross-process worker lock survive restarts.

Cleanup removes only the project's downloaded trailers, voice folder, known render intermediates and redundant private upload MP4. Final exports, thumbnails, movie/review DB records, upload status, shared music and resources referenced by other projects are retained. Shared resources skipped during cleanup remain on disk. Old uploads without a recorded completion time get a new 48-hour grace period from enrollment; their backup can start immediately.

Backend `.env` needs `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET` and optionally `CLOUDINARY_VIDEO_FOLDER` (default `movie-suggestion/reviews`). Credentials were copied locally from `D:\movie_review\.env`; they are never sent to the frontend. No Supabase setup is used. Cloudinary stores the video using its normal video delivery URL; the URL is saved in the application's SQLite DB.

The worker starts with FastAPI and scans completed private upload jobs every minute, one at a time. Keep the backend running; downtime delays work, and the next start catches up. The upload panel shows backup state, eligibility date, errors and a backup download link.

API: `GET /api/youtube-upload/{project_id}` returns `archive` and `archive_configured` alongside the upload job. `GET /api/youtube-upload/{project_id}/archive-video` streams the saved backup through the locally restricted API.

Cloudinary account storage, bandwidth and maximum video-size limits still apply. Failed backups never enable resource cleanup.

Reference: [Cloudinary Python chunked video uploads](https://cloudinary.com/documentation/django_image_and_video_upload).
