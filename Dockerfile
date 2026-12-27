FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Keep the runtime image lean and use packages available in Debian Bookworm.
# fonts-noto-ui-core is not present in every Debian mirror; fonts-noto-core
# already supplies the standard Noto UI families needed by the app.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ca-certificates \
        nodejs npm \
        ffmpeg \
        libgomp1 \
        fonts-dejavu-core \
        fonts-noto-core \
        fonts-noto-cjk \
        fonts-noto-color-emoji \
        fonts-symbola \
        fonts-unifont \
        espeak-ng \
        espeak-ng-data \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt ./
RUN python -m pip install --upgrade pip setuptools wheel \
    && python -m pip install --prefer-binary -r requirements.txt

COPY . .

RUN npm install --prefix /app/darkgap --no-audit --no-fund \
    && npm run build --prefix /app/darkgap

EXPOSE 8080

CMD ["python", "/app/run_all.py"]
