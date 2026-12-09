# Test fixture for the Clean-Room Run: the same stage names and layout as the factory's web Dockerfile, with no
# dependencies to install. `runner` carries the migration script as well as the app server.
FROM node:20-alpine AS base
RUN corepack enable && corepack prepare pnpm@12.25.1 --activate
WORKDIR /app

FROM base AS builder
COPY . .

FROM node:20-alpine AS runner
RUN apk add --no-cache curl
WORKDIR /app
COPY --from=builder /app/apps/web/server.js ./apps/web/server.js
COPY --from=builder /app/apps/web/scripts ./apps/web/scripts
ENV NODE_ENV=production PORT=3000 HOSTNAME=0.0.0.0
EXPOSE 3000
CMD ["node", "apps/web/server.js"]
