# Instagram Reels for @reelybee11

Open the local app at http://localhost:3001/uploads, select a completed project, and use the **Instagram Reels** panel below YouTube. It supports Instagram Login, a separate caption, a project thumbnail or custom cover upload, publish now, and a date/time schedule in India Standard Time. Instagram jobs are created only by clicking Publish/Schedule.

## One-time Meta setup

1. Sign in at https://developers.facebook.com/apps/ with the Meta developer account that will own this integration. Complete developer registration if requested.
2. Create an app for the Instagram API and add **Instagram API with Instagram Login**. Meta may phrase the use case as managing Instagram content/messages. Choose the Instagram Login setup, which uses `graph.instagram.com` and does not require linking a Facebook Page.
3. Add the professional account **@reelybee11** as an Instagram tester/account, and accept its tester invitation in Instagram if requested. For accounts with app roles, use the development/test access flow; serving other users can require App Review/Advanced Access.
4. In Instagram Business Login settings, register the exact callback URL you will use. It must route to this backend's `/api/instagram/oauth/callback`. Use an approved HTTPS URL; if Meta accepts your local test callback, use `http://localhost:8001/api/instagram/oauth/callback`. The backend does not create a tunnel or expose itself automatically.
5. Copy the **Instagram App ID** and **Instagram App Secret** from the Instagram product configuration into the local `backend/.env`. Do not paste the secret into chat or commit it:

   ```dotenv
   INSTAGRAM_APP_ID=your_instagram_app_id
   INSTAGRAM_APP_SECRET=your_instagram_app_secret
   INSTAGRAM_REDIRECT_URI=your_exact_registered_callback_url
   INSTAGRAM_API_VERSION=v25.0
   INSTAGRAM_USERNAME=reelybee11
   ```

6. Restart the backend after changing `.env`, open **Video Publishing**, click **Connect Instagram**, sign in as **@reelybee11**, and grant `instagram_business_basic` and `instagram_business_content_publish`. The backend rejects a different username. The panel should show **Connected: @reelybee11**.

Reference: [Meta's official Instagram API collection](https://www.postman.com/meta/instagram/collection/6yqw8pt/instagram-api), [Instagram Login](https://developers.facebook.com/docs/instagram-platform/instagram-api-with-instagram-login/business-login/), [Content Publishing](https://developers.facebook.com/docs/instagram-platform/instagram-api-with-instagram-login/content-publishing/).

## Publishing and covers

- Complete a final video export. Select the project thumbnail or upload a JPEG/PNG/WebP cover, then inspect the cover preview. Covers are center-cropped to 1080 × 1920 JPEG. Changes affect Instagram's selected cover, not the project's original thumbnail.
- Edit the Instagram caption (maximum 2,200 characters), choose feed sharing, and click **Publish Reel now** or choose a future **IST** date/time and click **Schedule Reel**.
- The backend snapshots the video, cover, caption, account and schedule. It prepares a 1080 × 1920 H.264/AAC MP4 at 30 fps, AAC 48 kHz/128 kbps, then serves video/cover using the existing Cloudinary configuration. Reels must be 3–900 seconds and below 1 GB.
- The `cover_url` is sent while creating the Reel container. Instagram determines the final display/crop. `SUBMITTED` means the cover was sent to Instagram; it does not claim visual verification. Check the actual Reel/profile after publication. Published covers are not edited through this integration.
- Cloudinary assets are uploaded with deterministic IDs per queued job and retained. This integration does not delete its snapshots or remote media automatically.

## Scheduling and recovery

This is an app-managed schedule, not a scheduled item in Meta Business Suite. Keep the backend and internet running. The queue lives in SQLite; snapshots/tokens live outside public storage in ignored `backend/.instagram_private/`. Tokens are never returned to the frontend. Long-lived tokens are refreshed near expiry when eligible; revoked access requires reconnecting. **Disconnect** removes the local token; revoke the app's access separately in Instagram if needed.

Preparation starts at most 10 minutes before the requested release so far-future containers do not expire before publication. Publishing starts after Instagram reports `FINISHED`, and never before the selected time. Processing/conversion can delay publication. A schedule more than 15 minutes late becomes `MISSED`; cancel it and select a new time. A queued job can be cancelled until preparation starts.

Repeated clicks return the same job. An interrupted create/publish request is never repeated automatically. `NEEDS_ATTENTION` requires inspecting the profile/container before any manual repost. `PUBLISHED_UNCONFIRMED` means Instagram reports the container published but the response containing its media ID was lost. A `PUBLISHED` job has an actual media ID. Read/network failures retry without creating another Reel.

## Local API

- `GET /api/instagram/account`
- `POST /api/instagram/oauth/start`, `GET /api/instagram/oauth/callback`, `POST /api/instagram/oauth/disconnect`
- `GET /api/instagram/{project_id}`
- `POST /api/instagram/{project_id}` with `caption`, optional timezone-aware `publish_at`, and `share_to_feed`
- `POST /api/instagram/{project_id}/cancel`
- `GET /api/instagram/{project_id}/cover`
- `POST /api/instagram/{project_id}/cover` with multipart `file`

All controls except the state-validated OAuth callback require a local client/trusted localhost origin. If an HTTPS reverse proxy is used for the callback, expose only that path and keep account/publishing controls local.
