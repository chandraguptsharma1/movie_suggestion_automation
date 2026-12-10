# 🚀 Online 24/7 Free Deployment Guide (Hugging Face Spaces + Vercel)

Bina kisi Debit/Credit card ke **₹0** me is app ko online live karne ke liye **Hugging Face Spaces (Backend)** + **Vercel (Frontend)** sabse best setup hai.

---

## 🏗️ Architecture (100% Free, Zero Card)

1. **Frontend → Vercel** (`frontend/`, Next.js static export): Fast HTTPS UI jo aap phone ya laptop kahin se bhi open kar sakte hain.
2. **Backend → Hugging Face Spaces (Docker SDK)** (Root `Dockerfile`, port `7860`, **2 vCPU + 16 GB RAM**): FFmpeg, `yt-dlp`, `rapidocr-onnxruntime`, Hindi Devanagari fonts, aur background auto-publishing workers yahin chalenge.
3. **Database & OAuth Backup → Private Hugging Face Dataset** (`HF_PERSISTENCE_REPO`): Kyunki free Space restart hone par disk reset hota hai, backend startup par `movie_suggestion.db` aur YouTube/Instagram tokens automatic restore karta hai aur har change par sync karta hai.
4. **Media Backup → Cloudinary Free Tier**: Rendered videos aur Instagram Reels covers Cloudinary par safely store hote hain.
5. **Keep-Alive (No 48h Sleep) → cron-job.org / UptimeRobot**: Har 6–12 ghante me `/api/health` ping karne se Space awake rehta hai.

---

## Step 1: Private Backup Dataset Banayein (Database & Tokens ke liye)

1. [huggingface.co](https://huggingface.co/) par free account banayein (GitHub/email se, koi card nahi).
2. **New Dataset** click karein → Name dein (e.g. `movie-studio-backup`) → **Private** select karein → Create.
3. **Settings → Access Tokens → Create new token** → **Write** permission ke saath token banakar copy kar lein (`hf_...`).
4. *(Optional par Recommended)* Agar aap chahte hain aapke purane local projects bhi online aa jayein, toh apne PC se ye files us private dataset ke `backup/` folder me upload kar dein:
   * `backend/storage/movie_suggestion.db` → `backup/movie_suggestion.db`
   * `backend/.youtube_private/client_secret.json` → `backup/youtube_client_secret.json`
   * `backend/.youtube_private/youtube_token.json` → `backup/youtube_token.json`
   * `backend/.instagram_private/token.json` → `backup/instagram_token.json`

---

## Step 2: Backend ko Hugging Face Spaces par Deploy Karein

1. Apna latest code GitHub par push karein (root `Dockerfile` aur `README.md` already HF Spaces ke liye configured hain).
2. [huggingface.co/new-space](https://huggingface.co/new-space) par jayein:
   * **Space name:** e.g. `movie-studio-backend`
   * **SDK:** **Docker** → **Blank**
   * **Hardware:** **CPU basic · 2 vCPU · 16 GB · FREE**
   * **Visibility:** **Public** rakhein (Vercel frontend se call karne ke liye; aapka backend `STUDIO_ACCESS_KEY` password se protected rahega!).
3. Space ke **Files** tab me GitHub repo push karein (ya local repo me HF remote add karke push karein):
   ```bash
   git remote add hf https://huggingface.co/spaces/<YOUR_HF_USERNAME>/movie-studio-backend
   git push hf master:main
   ```
   *(Password prompt par apna `HF_TOKEN` paste karein).*
4. Space ke **Settings → Variables and secrets** me **New secret** add karein:
   * `STUDIO_ACCESS_KEY`: Apna strong password banayein (yahi frontend unlock karne ke kaam aayega!)
   * `HF_PERSISTENCE_REPO`: `<YOUR_HF_USERNAME>/movie-studio-backup`
   * `HF_TOKEN`: Aapka Write HF token (`hf_...`)
   * `GEMINI_API_KEY`: Aapki Gemini API key(s)
   * `SARVAM_API_KEY`: Aapki Sarvam AI key
   * `TMDB_API_KEY`: Aapki TMDB key
   * `TMDB_BEARER_TOKEN`: Aapka TMDB bearer token
   * `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET`: Instagram Reels & video backup ke liye
   * `YOUTUBE_COOKIES`: Apne browser se exported YouTube `cookies.txt` ka text (taaki cloud IP par `yt-dlp` trailer download block na ho)
   * `YOUTUBE_CLIENT_SECRET_JSON`: *(Agar dataset me upload nahi kiya)* Google OAuth `client_secret.json` ka poora JSON text
   * `YOUTUBE_OAUTH_REDIRECT_URI`: `https://<YOUR_HF_USERNAME>-movie-studio-backend.hf.space/api/youtube/oauth/callback`
   * `INSTAGRAM_APP_ID`, `INSTAGRAM_APP_SECRET`, `INSTAGRAM_REDIRECT_URI`: `https://<YOUR_HF_USERNAME>-movie-studio-backend.hf.space/api/instagram/oauth/callback`
   * `CORS_ORIGINS`: `*` (ya Vercel URL banne ke baad `https://your-app.vercel.app`)
   * `ALLOWED_ORIGINS`: Vercel deploy hone ke baad `https://your-app.vercel.app` daal dein.
5. Aapka live Backend URL ban jayega:
   `https://<YOUR_HF_USERNAME>-movie-studio-backend.hf.space`
   (Check karein browser me `/api/health` open karke: `{"status":"healthy","database":"connected"}` aana chahiye).

---

## Step 3: Frontend ko Vercel par Deploy Karein (100% Free)

1. [vercel.com](https://vercel.com/) par GitHub se login karein.
2. **Add New → Project** → apna GitHub repo import karein.
3. **Root Directory** me `frontend` select karein.
4. **Environment Variables** add karein:
   * `NEXT_PUBLIC_API_URL`: `https://<YOUR_HF_USERNAME>-movie-studio-backend.hf.space/api`
   * `NEXT_PUBLIC_MEDIA_URL`: `https://<YOUR_HF_USERNAME>-movie-studio-backend.hf.space`
5. **Deploy** click karein!
6. Vercel URL milne ke baad (e.g. `https://movie-studio.vercel.app`):
   * HF Space Secrets me `ALLOWED_ORIGINS` = `https://movie-studio.vercel.app` update karein.
   * Google Cloud Console (YouTube OAuth) aur Meta App (Instagram OAuth) me apna HF Space callback URL register kar dein.
7. Ab phone ya laptop me Vercel URL kholein → apna `STUDIO_ACCESS_KEY` dalein → **Studio Live!**

---

## Step 4: 48-Hour Sleep Rokne ke liye Free Keep-Alive Ping

1. [cron-job.org](https://cron-job.org/) ya [uptimerobot.com](https://uptimerobot.com/) par free account banayein (no card).
2. Ek HTTP `GET` job banayein:
   * **URL:** `https://<YOUR_HF_USERNAME>-movie-studio-backend.hf.space/api/health`
   * **Interval:** Every `6 hours` (ya `30 minutes`).
3. Ab aapka laptop band hone par bhi Space awake rahega!
