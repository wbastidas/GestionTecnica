# API, worker y planificador (Celery) de Gestión Técnica
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 TZ=America/Guayaquil
WORKDIR /app
COPY pyproject.toml ./
# Controladores para leer la geodatabase del SIG (Oracle / SQL Server): docker compose build --build-arg CON_SIG=true
ARG CON_SIG=false
# CA corporativa opcional (proxy con inspección TLS): docker build --secret id=ca_corporativa,src=ca.crt
RUN --mount=type=secret,id=ca_corporativa,required=false \
    python -c "import tomllib; print('\n'.join(tomllib.load(open('pyproject.toml','rb'))['project']['dependencies']))" > requisitos.txt \
    && if [ -f /run/secrets/ca_corporativa ]; then export PIP_CERT=/run/secrets/ca_corporativa; fi \
    && if [ "$CON_SIG" = "true" ]; then python -c "import tomllib; print('\n'.join(tomllib.load(open('pyproject.toml','rb'))['project']['optional-dependencies']['sig']))" >> requisitos.txt; fi \
    && pip install -r requisitos.txt
COPY alembic.ini ./
COPY alembic ./alembic
COPY app ./app
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
RUN chmod +x /usr/local/bin/docker-entrypoint.sh && useradd -m -u 10001 gestion && mkdir -p /datos && chown gestion /datos
USER gestion
EXPOSE 8000
ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["api"]
