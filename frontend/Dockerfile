# HealthGrid frontend: production image (Stage 8).
#
# Stage 1 builds the static SPA with Node. Stage 2 serves it with an unprivileged nginx
# that also reverse-proxies /api (REST + WebSocket) to the backend, so the browser talks
# to a single origin (no CORS, SameSite=strict refresh cookie keeps working).

FROM node:24-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
# Only VITE_* values end up in the bundle; never pass secrets here.
ARG VITE_API_BASE_URL=/api
ARG VITE_MAP_TILE_URL=https://tile.openstreetmap.org/{z}/{x}/{y}.png
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL \
    VITE_MAP_TILE_URL=$VITE_MAP_TILE_URL
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.27-alpine
COPY nginx/default.conf /etc/nginx/conf.d/default.conf
COPY nginx/security-headers.inc /etc/nginx/snippets/security-headers.inc
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=3s --retries=3 \
  CMD wget -qO- http://127.0.0.1:8080/nginx-health >/dev/null || exit 1
