# Oil Spill Guardian - frontend image (Vite build -> nginx static host + proxy)
# Build stage: compile the TypeScript / Vite SPA.
FROM node:22-alpine AS build
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# Runtime stage: nginx serves the static build and proxies /api + /ws to the backend.
FROM nginx:1.27-alpine
COPY --from=build /app/dist /usr/share/nginx/html
COPY docker/nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]