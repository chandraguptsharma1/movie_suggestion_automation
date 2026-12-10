FROM python:3.12-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    DEBIAN_FRONTEND=noninteractive \
    PORT=8000

WORKDIR /app

# Install system dependencies: FFmpeg, Node.js (yt-dlp), OpenCV runtime libs, and Devanagari/Latin fonts
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    curl \
    nodejs \
    libgl1 \
    libglib2.0-0 \
    fontconfig \
    fonts-dejavu-core \
    fonts-freefont-ttf \
    fonts-noto-core \
    fonts-liberation \
    && rm -rf /var/lib/apt/lists/*

# Map Windows ASS subtitle font names (Nirmala UI, Arial) to installed Linux fonts
RUN printf '%s\n' \
    '<?xml version="1.0"?>' \
    '<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">' \
    '<fontconfig>' \
    '  <alias><family>Nirmala UI</family><prefer><family>Noto Sans Devanagari</family><family>Noto Sans</family></prefer></alias>' \
    '  <alias><family>Arial</family><prefer><family>Liberation Sans</family><family>Noto Sans</family></prefer></alias>' \
    '</fontconfig>' > /etc/fonts/local.conf \
    && fc-cache -f

# Install python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy backend code, assets, and config
COPY app ./app
COPY assets ./assets
COPY config ./config

# Create writable storage and private directories
RUN mkdir -p storage/audio storage/source_videos storage/thumbnails storage/final_videos .youtube_private .instagram_private \
    && chmod -R 777 /app/storage /app/.youtube_private /app/.instagram_private

EXPOSE 7860 8000 10000

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
