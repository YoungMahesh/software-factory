# Factory-owned (ADR 0137): synced into the project by `modal-sandbox projects sync`,
# never edited by hand. Expects the workspace layout of the App Template: the web
# app in apps/web, a committed pnpm-lock.yaml, and `output: "standalone"` in its
# Next config. Per-project values arrive as build arguments and environment
# variables, never as edits to this file.
FROM node:20-alpine AS base
RUN apk add --no-cache libc6-compat openssl
RUN corepack enable && corepack prepare pnpm@12.25.1 --activate
WORKDIR /app

FROM base AS builder
WORKDIR /app
COPY . .

ARG NEXT_PUBLIC_APP_URL=""
ARG EXPO_PUBLIC_API_URL=""
ENV NEXT_PUBLIC_APP_URL=${NEXT_PUBLIC_APP_URL}
ENV EXPO_PUBLIC_API_URL=${EXPO_PUBLIC_API_URL}
ENV NEXT_TELEMETRY_DISABLED=1

RUN pnpm install --frozen-lockfile
ENV NODE_ENV=production
RUN pnpm --filter ./apps/web build
RUN mkdir -p /app/apps/web/public

FROM node:20-alpine AS runner
RUN apk add --no-cache libc6-compat openssl curl
WORKDIR /app

ENV NODE_ENV=production
ENV NEXT_TELEMETRY_DISABLED=1
ENV PORT=3000
ENV HOSTNAME="0.0.0.0"

COPY --from=builder /app/apps/web/.next/standalone ./
COPY --from=builder /app/apps/web/.next/static ./apps/web/.next/static
COPY --from=builder /app/apps/web/public ./apps/web/public

EXPOSE 3000
CMD ["node", "apps/web/server.js"]
