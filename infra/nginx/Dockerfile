# Imagen de entrada: compila la PWA y la sirve con Nginx + ModSecurity (OWASP CRS).
# Contexto de construcción: raíz del repositorio.
FROM node:22-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN --mount=type=secret,id=ca_corporativa,required=false \
    if [ -f /run/secrets/ca_corporativa ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/ca_corporativa npm_config_cafile=/run/secrets/ca_corporativa; fi \
    && npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM owasp/modsecurity-crs:nginx-alpine
COPY --from=web /web/dist /usr/share/nginx/html
COPY infra/nginx/default.conf.template /etc/nginx/templates/conf.d/default.conf.template
COPY infra/nginx/includes/ /etc/nginx/templates/includes/
COPY infra/nginx/paises-bloqueados.conf /etc/nginx/gt/paises-bloqueados.conf
COPY infra/nginx/REQUEST-900-EXCLUSION-RULES-BEFORE-CRS.conf /opt/owasp-crs/rules/REQUEST-900-EXCLUSION-RULES-BEFORE-CRS.conf
