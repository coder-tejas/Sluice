# syntax=docker/dockerfile:1.7
FROM node:22-alpine AS base
ENV PNPM_HOME="/pnpm"
ENV PATH="$PNPM_HOME:$PATH"
RUN corepack enable && apk add --no-cache libc6-compat

FROM base AS deps
WORKDIR /repo
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY apps/dashboard/package.json apps/dashboard/package.json
COPY packages/typescript/types/package.json packages/typescript/types/package.json
COPY packages/typescript/sdk/package.json packages/typescript/sdk/package.json
COPY packages/typescript/ui/package.json packages/typescript/ui/package.json
RUN pnpm install --frozen-lockfile --filter @sluice/dashboard...

FROM base AS builder
WORKDIR /repo
ARG NEXT_PUBLIC_ENVIRONMENT=production
ARG NEXT_PUBLIC_ROUTER_PUBLIC_URL=http://localhost:8001
ARG NEXT_PUBLIC_ARTIFACT_QUOTA_BYTES=107374182400
ENV NEXT_PUBLIC_ENVIRONMENT=$NEXT_PUBLIC_ENVIRONMENT
ENV NEXT_PUBLIC_ROUTER_PUBLIC_URL=$NEXT_PUBLIC_ROUTER_PUBLIC_URL
ENV NEXT_PUBLIC_ARTIFACT_QUOTA_BYTES=$NEXT_PUBLIC_ARTIFACT_QUOTA_BYTES
ENV NEXT_TELEMETRY_DISABLED=1
COPY --from=deps /repo/node_modules ./node_modules
COPY --from=deps /repo/apps/dashboard/node_modules ./apps/dashboard/node_modules
COPY . .
RUN pnpm --filter @sluice/dashboard build

FROM base AS runner
WORKDIR /app
ENV NODE_ENV=production
ENV NEXT_TELEMETRY_DISABLED=1
ENV HOSTNAME=0.0.0.0
ENV PORT=3100
RUN addgroup --system --gid 1001 nodejs && adduser --system --uid 1001 nextjs
COPY --from=builder --chown=nextjs:nodejs /repo/apps/dashboard/.next/standalone ./
COPY --from=builder --chown=nextjs:nodejs /repo/apps/dashboard/.next/static ./apps/dashboard/.next/static
COPY --from=builder --chown=nextjs:nodejs /repo/apps/dashboard/public ./apps/dashboard/public
USER nextjs
EXPOSE 3100
HEALTHCHECK --interval=15s --timeout=3s --start-period=20s --retries=3 CMD wget -qO- http://127.0.0.1:3100/api/health >/dev/null || exit 1
CMD ["node", "apps/dashboard/server.js"]
