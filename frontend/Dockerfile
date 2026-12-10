# Auditor do ledger VAIJUNTO: build estático (Vite) servido pelo nginx.
# O frontend é SÓ leitura e verificação: conecta direto nos nós do ledger
# (CORS liberado nos nós) — a auditoria não passa por servidor de empresa.
FROM node:20-alpine AS build
WORKDIR /app
COPY package.json ./
RUN npm install --no-audit --no-fund
COPY vite.config.js index.html ./
COPY src/ src/
RUN npm run build

FROM nginx:alpine
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
