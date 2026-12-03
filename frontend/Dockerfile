# syntax=docker/dockerfile:1.7
# Two targets:
#   dev  (default for docker-compose.yml): Vite dev server with hot reload
#   prod (docker-compose.prod.yml): static build served by Caddy, which also proxies the API

FROM node:24-alpine AS deps
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci

FROM deps AS build
COPY . .
RUN npm run build

FROM caddy:2-alpine AS prod
COPY --from=build /app/dist /srv
COPY Caddyfile /etc/caddy/Caddyfile

FROM deps AS dev
COPY . .
EXPOSE 5173
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]
