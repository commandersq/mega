# Build the DarkGap frontend with a supported, consistent Node runtime.
FROM node:22-bookworm-slim AS frontend-build

WORKDIR /app/darkgap

COPY darkgap/package.json ./
RUN npm install --no-audit --no-fund

COPY darkgap/ ./
RUN node --version \
    && npm --version \
    && npm run build


# Keep the existing Python runtime and add the same Node runtime for DarkGap's server.
FROM python:3.12-slim-bookworm AS runtime

COPY --from=frontend-build /usr/local/bin/node /usr/local/bin/node
COPY --from=frontend-build /usr/local/bin/npm /usr/local/bin/npm
COPY --from=frontend-build /usr/local/bin/npx /usr/local/bin/npx
COPY --from=frontend-build /usr/local/lib/node_modules /usr/local/lib/node_modules

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    NODE_OPTIONS=--max-old-space-size=1536

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ca-certificates \
        ffmpeg \
        libgomp1 \
        libstdc++6 \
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

# Reuse the frontend built with Node 22 and the matching Node dependencies.
COPY --from=frontend-build /app/darkgap/node_modules /app/darkgap/node_modules
COPY --from=frontend-build /app/darkgap/dist /app/darkgap/dist

EXPOSE 8080

CMD ["python", "/app/run_all.py"]
