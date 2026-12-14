#!/bin/sh
# Roles del contenedor: api (migra y, si se pide, carga datos demo), worker, beat, o cualquier comando.
set -e
case "$1" in
  api)
    echo "Aplicando migraciones..."
    for i in 1 2 3 4 5 6 7 8 9 10; do
      alembic upgrade head && break
      echo "Base de datos no disponible, reintento $i"; sleep 5
    done
    echo "Cargando roles, permisos, parámetros y catálogos base..."
    if [ "${GT_CARGAR_DEMO:-false}" = "true" ]; then
      python -m app.seed.base --catalogos-ejemplo
    else
      python -m app.seed.base
    fi
    if [ "${GT_CARGAR_DEMO:-false}" = "true" ]; then
      echo "Cargando datos de DEMOSTRACIÓN (ficticios)..."
      python -m app.seed.demo
    fi
    # Métricas de Prometheus compartidas entre los procesos de uvicorn
    export PROMETHEUS_MULTIPROC_DIR=/tmp/metricas
    rm -rf "$PROMETHEUS_MULTIPROC_DIR" && mkdir -p "$PROMETHEUS_MULTIPROC_DIR"
    exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips "*" \
      --workers "${GT_API_PROCESOS:-2}" --no-server-header
    ;;
  worker)
    exec celery -A app.tasks.celery_app:celery worker --loglevel=INFO --concurrency "${GT_WORKER_PROCESOS:-2}"
    ;;
  beat)
    exec celery -A app.tasks.celery_app:celery beat --loglevel=INFO --schedule /datos/celerybeat-schedule
    ;;
  *)
    exec "$@"
    ;;
esac
