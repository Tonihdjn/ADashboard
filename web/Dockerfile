FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
# Both values are compiled into the build: rewrite target and optional direct API base.
ARG API_PROXY_TARGET=http://backend:8000
ARG NEXT_PUBLIC_API_BASE=
ENV API_PROXY_TARGET=$API_PROXY_TARGET NEXT_PUBLIC_API_BASE=$NEXT_PUBLIC_API_BASE
RUN npm run build

FROM node:22-alpine
WORKDIR /app
ENV NODE_ENV=production
COPY --from=build /app/package.json /app/package-lock.json ./
RUN npm ci --omit=dev
COPY --from=build /app/.next ./.next
COPY --from=build /app/next.config.mjs ./
USER node
CMD ["sh", "-c", "npx next start -H 0.0.0.0 -p ${PORT:-3000}"]
