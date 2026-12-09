# Factory-owned (ADR 0137): synced into the project by `modal-sandbox projects sync`,
# never edited by hand. Expects the workspace layout of the App Template: the web
# app in apps/web, a committed pnpm-lock.yaml, and `output: "standalone"` in its
# Next config. Per-project values arrive through the runtime environment, never
# as edits to this file. The Node major follows the shared sandbox image.
FROM node:24-alpine AS base
RUN apk add --no-cache libc6-compat openssl
RUN corepack enable && corepack prepare pnpm@12.25.1 --activate
WORKDIR /app

FROM base AS builder
WORKDIR /app
COPY . .

ENV NEXT_TELEMETRY_DISABLED=1

RUN pnpm install --frozen-lockfile
ENV NODE_ENV=production
RUN pnpm --filter ./apps/web build
RUN mkdir -p /app/apps/web/public /app/apps/web/scripts /app/apps/web/drizzle

FROM node:24-alpine AS runner
RUN apk add --no-cache libc6-compat openssl curl
WORKDIR /app

ENV NODE_ENV=production
ENV NEXT_TELEMETRY_DISABLED=1
ENV PORT=3000
ENV HOSTNAME="0.0.0.0"

COPY --from=builder /app/apps/web/.next/standalone ./
COPY --from=builder /app/apps/web/.next/static ./apps/web/.next/static
COPY --from=builder /app/apps/web/public ./apps/web/public
# Next's standalone trace follows the web server, not the separately invoked
# migration command. Keep the installed workspace modules, migration script,
# and project SQL folder so both package and project migrations resolve.
COPY --from=builder /app/node_modules ./node_modules
COPY --from=builder /app/apps/web/node_modules ./apps/web/node_modules
COPY --from=builder /app/apps/web/scripts ./apps/web/scripts
COPY --from=builder /app/apps/web/drizzle ./apps/web/drizzle

EXPOSE 3000
CMD ["node", "apps/web/server.js"]
