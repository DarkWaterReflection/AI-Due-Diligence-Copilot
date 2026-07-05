# syntax=docker/dockerfile:1

# ---------------------------------------------------------------------------
# AI Due Diligence Copilot — frontend image (Vite/React build -> nginx serve)
#
# Two stages:
#   * build — node:20 compiles the TypeScript/React app into static assets.
#   * serve — nginx:alpine serves the static build with SPA history fallback.
#
# The backend URL is a BUILD-TIME concern for Vite: VITE_API_URL is inlined
# into the bundle by `vite build`. Pass it with --build-arg VITE_API_URL=...
# If left empty, the client falls back to "/api" (see src/api/client.ts) and
# nginx proxies /api -> backend (see nginx.conf).
# ---------------------------------------------------------------------------

# --- Stage 1: build ---------------------------------------------------------
FROM node:20-slim AS build

WORKDIR /app

# VITE_ vars must be present before `vite build` to be inlined into the bundle.
ARG VITE_API_URL=""
ENV VITE_API_URL=${VITE_API_URL}

# Install deps first for better layer caching. `npm ci` requires a committed
# package-lock.json; the frontend agent is expected to commit one.
COPY package*.json ./
RUN npm ci

# App sources + build (package.json build = "tsc -b && vite build" -> dist/).
COPY . .
RUN npm run build

# --- Stage 2: serve ---------------------------------------------------------
FROM nginx:alpine AS serve

# SPA-aware config with /api reverse proxy to the backend service.
COPY nginx.conf /etc/nginx/conf.d/default.conf

# Static build output.
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD wget -qO- http://localhost:80/ >/dev/null 2>&1 || exit 1

CMD ["nginx", "-g", "daemon off;"]
