# syntax=docker/dockerfile:1
# KPR Agent99 AI - dashboard (Next.js standalone output).
# NEXT_PUBLIC_API_URL is inlined into the browser bundle at BUILD time, so it is a build arg:
#   docker build --build-arg NEXT_PUBLIC_API_URL=https://api.example.com/api/v1 -t kpr-frontend .
# It is a public URL, never a secret: provider keys stay in the backend.
FROM node:24-alpine AS deps
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund

# ---- test: vitest suite ----
FROM deps AS test
COPY . .
CMD ["npm", "test"]

# ---- build ----
FROM deps AS build
ARG NEXT_PUBLIC_API_URL=http://localhost:8000/api/v1
ENV NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL \
    NEXT_TELEMETRY_DISABLED=1
COPY . .
RUN mkdir -p public && npm run build

# ---- runtime ----
FROM node:24-alpine AS runtime
WORKDIR /app
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    PORT=3000 \
    HOSTNAME=0.0.0.0
COPY --from=build --chown=node:node /app/.next/standalone ./
COPY --from=build --chown=node:node /app/.next/static ./.next/static
COPY --from=build --chown=node:node /app/public ./public
USER node
EXPOSE 3000
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=5 \
  CMD wget -q -O /dev/null http://127.0.0.1:3000/login || exit 1
CMD ["node", "server.js"]
