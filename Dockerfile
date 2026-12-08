# PowerStage web: the Python engine/API serving the built React UI, in one image.
#   docker build -t powerstage .
#   docker run -p 8080:8080 powerstage
# Then open http://localhost:8080.

# -- 1. build the UI with Vite+ (pnpm and versions pinned by web/package.json + pnpm-lock.yaml)
FROM node:26-slim AS web
# pnpm goes on first: npm refuses to run in web/, whose devEngines names pnpm
RUN npm install --global pnpm@12.25.1
WORKDIR /src/web
COPY web/package.json web/pnpm-lock.yaml web/pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile
COPY web/ ./
# the path the UI is served under (/tool/powerstage/ behind the Cloudflare Worker in deploy/cloudflare)
ARG POWERSTAGE_BASE=/
RUN POWERSTAGE_BASE=$POWERSTAGE_BASE pnpm exec vp build

# -- 2. the API server
FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src/ src/
RUN uv pip install --system --no-cache .
COPY --from=web /src/web/dist /app/web/dist
ENV POWERSTAGE_WEB_DIST=/app/web/dist \
    PYTHONUNBUFFERED=1
EXPOSE 8080
RUN useradd --create-home powerstage
USER powerstage
CMD ["uvicorn", "powerstage.server.app:app", "--host", "0.0.0.0", "--port", "8080", "--proxy-headers"]
