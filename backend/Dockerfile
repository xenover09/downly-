FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# FFmpeg merges video+audio and converts MP3; Node.js lets yt-dlp solve YouTube JS challenges (yt-dlp-ejs).
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg ca-certificates curl gnupg bash \
    && curl -fsSL https://deb.nodesource.com/setup_22.x | bash - \
    && apt-get install -y --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/*

RUN adduser --disabled-password --gecos "" appuser

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

USER appuser

EXPOSE 8000

# Honor the platform-provided PORT (Render/Railway/Fly) and default to 8000 (Docker Compose).
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
