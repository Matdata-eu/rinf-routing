# --- build stage ---
# The static bundle is the same on every architecture, so build it natively on
# the builder's platform; npm under qemu emulation crashes (illegal instruction).
FROM --platform=$BUILDPLATFORM node:26-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
# What's new on the About page comes from the repository's CHANGELOG.md (#338): docker compose
# passes the repository as the `repo` build context.
COPY --from=repo CHANGELOG.md /CHANGELOG.md
ENV RR_CHANGELOG=/CHANGELOG.md
# Shown in the About dialog; CI passes the release tag (falls back to package.json).
ARG APP_VERSION
ENV APP_VERSION=$APP_VERSION
RUN npm run build

# --- runtime stage ---
FROM nginx:1.31-alpine
# The base image's Alpine packages lag behind their security fixes (#432, the Security workflow).
RUN apk upgrade --no-cache
# A template: the image's entrypoint fills in ${RR_NGINX_*} at start (docs/operations.md, Limits).
COPY nginx.conf /etc/nginx/templates/default.conf.template
COPY security-headers.conf security-headers-tt.conf /etc/nginx/snippets/
ENV RR_NGINX_API_RATE=5 RR_NGINX_TILE_RATE=50 RR_NGINX_TRUSTED_PROXY=127.0.0.1/32
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --start-interval=2s \
  CMD wget -q -O /dev/null http://127.0.0.1/ || exit 1
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
