# Stage 1: Build
FROM node:22.23.3-alpine3.24 AS build
WORKDIR /app
COPY package*.json ./
RUN npm ci
COPY . .
# Variáveis VITE_* são embutidas no bundle em tempo de build
ARG VITE_API_URL
ARG VITE_TURNSTILE_SITE_KEY
ARG VITE_CADASTRO_PUBLICO=true
ENV VITE_API_URL=$VITE_API_URL \
    VITE_TURNSTILE_SITE_KEY=$VITE_TURNSTILE_SITE_KEY \
    VITE_CADASTRO_PUBLICO=$VITE_CADASTRO_PUBLICO
RUN npm run build

# Stage 2: Serve
# 1.30.7: correção de segurança do nginx (CVE-2026-113425, CVE-2026-123007 e outras), barradas pelo Trivy no Build
FROM nginx:1.30.7-alpine
# A imagem base é fixada por versão; as correções de segurança do Alpine entram a cada build
RUN apk upgrade --no-cache
# Defaults do template de cabeçalhos (sobrescreva no docker-compose)
ENV API_ORIGIN="" \
    CSP_HEADER_NAME=Content-Security-Policy-Report-Only
COPY nginx.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
