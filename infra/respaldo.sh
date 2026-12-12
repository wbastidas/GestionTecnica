#!/bin/sh
# Respaldos de MariaDB y MinIO (estrategia 3-2-1: copie el directorio de respaldos a otro medio y a otro sitio).
#
#   infra/respaldo.sh completo      volcado completo diario (gestion + keycloak, con la historia versionada)
#   infra/respaldo.sh incremental   binlogs cerrados desde el último respaldo (programar cada hora: RPO de 1 hora)
#   infra/respaldo.sh minio         réplica incremental de los buckets de MinIO
#   infra/respaldo.sh probar [arch] restaura el último volcado en una base temporal y verifica tablas y auditoría
#   infra/respaldo.sh limpiar       borra volcados y binlogs de más de GT_RESPALDO_DIAS días (por defecto 35)
#
# Los volcados y binlogs se guardan cifrados (AES-256, clave GT_RESPALDO_CLAVE de .env). Guarde esa clave y las de
# infra/mariadb/claves fuera del servidor: sin ellas los respaldos no se pueden usar.
# Ejemplo de cron (hora del servidor):
#   15 1 * * *  /opt/gestion-tecnica/infra/respaldo.sh completo && /opt/gestion-tecnica/infra/respaldo.sh minio
#   5 * * * *   /opt/gestion-tecnica/infra/respaldo.sh incremental
#   30 4 1 * *  /opt/gestion-tecnica/infra/respaldo.sh probar      (prueba de restauración mensual)
set -eu
cd "$(dirname "$0")/.."
[ -f .env ] || { echo "Falta .env (ejecute infra/generar-env.sh)"; exit 1; }
CLAVE=$(sed -n 's/^GT_RESPALDO_CLAVE=//p' .env)
[ -n "$CLAVE" ] || { echo "Defina GT_RESPALDO_CLAVE en .env"; exit 1; }
DESTINO=${GT_RESPALDO_DIR:-$(sed -n 's/^GT_RESPALDO_DIR=//p' .env)}
DESTINO=${DESTINO:-./respaldos}
DIAS=${GT_RESPALDO_DIAS:-35}
FECHA=$(date -u +%Y%m%dT%H%M%SZ)
umask 077
mkdir -p "$DESTINO/mariadb" "$DESTINO/binlog" "$DESTINO/minio"
export GT_RESPALDO_CLAVE="$CLAVE"

cifrar() { openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -salt -pass env:GT_RESPALDO_CLAVE; }
descifrar() { openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass env:GT_RESPALDO_CLAVE; }
en_mariadb() { docker compose exec -T mariadb sh -c "$1"; }
RAIZ='mariadb -uroot -p"$MARIADB_ROOT_PASSWORD"'

case "${1:-}" in
  completo)
    archivo="$DESTINO/mariadb/completo-$FECHA.sql.gz.enc"
    # --dump-history conserva la historia de las tablas versionadas; --flush-logs abre un binlog nuevo, así los
    # incrementales siguientes parten de este volcado.
    en_mariadb 'exec mariadb-dump -uroot -p"$MARIADB_ROOT_PASSWORD" --single-transaction --routines --triggers \
      --events --dump-history --flush-logs --master-data=2 --databases gestion keycloak' | gzip -6 | cifrar > "$archivo.tmp"
    mv "$archivo.tmp" "$archivo"
    sha256sum "$archivo" > "$archivo.sha256"
    echo "Volcado completo: $archivo ($(du -h "$archivo" | cut -f1))"
    ;;
  incremental)
    # Cierra el binlog en uso y copia (descifrados por el servidor y vueltos a cifrar aquí) los que aún no se copiaron
    en_mariadb "$RAIZ -e 'FLUSH BINARY LOGS'"
    actual=$(en_mariadb "$RAIZ -N -e 'SHOW MASTER STATUS'" | cut -f1)
    for b in $(en_mariadb "$RAIZ -N -e 'SHOW BINARY LOGS'" | cut -f1); do
      [ "$b" = "$actual" ] && continue
      [ -f "$DESTINO/binlog/$b.gz.enc" ] && continue
      # --raw escribe en un archivo (prefijo --result-file); se envía por la salida estándar y se borra
      en_mariadb "set -e; d=\$(mktemp -d); mariadb-binlog -uroot -p\"\$MARIADB_ROOT_PASSWORD\" --read-from-remote-server \
        --host=127.0.0.1 --raw --result-file=\$d/ $b; cat \$d/$b; rm -rf \$d" | gzip -6 | cifrar > "$DESTINO/binlog/$b.gz.enc.tmp"
      [ "$(descifrar < "$DESTINO/binlog/$b.gz.enc.tmp" | gunzip | head -c 4 | od -An -tx1 | tr -d ' ')" = "fe62696e" ] ||
        { rm -f "$DESTINO/binlog/$b.gz.enc.tmp"; echo "El binlog $b no se copió correctamente"; exit 1; }
      mv "$DESTINO/binlog/$b.gz.enc.tmp" "$DESTINO/binlog/$b.gz.enc"
      echo "Binlog copiado: $b"
    done
    ;;
  minio)
    red=$(docker inspect -f '{{range $k, $v := .NetworkSettings.Networks}}{{$k}} {{end}}' "$(docker compose ps -q minio)" | cut -d' ' -f1)
    usuario=$(sed -n 's/^MINIO_ROOT_USER=//p' .env); secreto=$(sed -n 's/^MINIO_ROOT_PASSWORD=//p' .env)
    imagen=$(sed -n 's/^MINIO_IMAGE=//p' .env); imagen=${imagen:-pgsty/minio:latest}
    # Réplica incremental. Los objetos se descargan descifrados: el disco de respaldos debe estar cifrado.
    docker run --rm --network "$red" -v "$(cd "$DESTINO/minio" && pwd):/respaldo" -e U="$usuario" -e S="$secreto" \
      --entrypoint sh "$imagen" -c 'set -e; mc alias set origen http://minio:9000 "$U" "$S" >/dev/null
        # La imagen de MinIO no trae sed ni awk: el nombre del bucket es el último campo de "mc ls".
        n=0
        for b in $(mc ls origen | while read -r linea; do set -- $linea; eval "echo \${$#}"; done); do
          b=${b%/}; mc mirror --quiet --overwrite --preserve "origen/$b" "/respaldo/$b"; n=$((n+1))
        done
        [ "$n" -gt 0 ] || { echo "No se encontraron buckets en MinIO" >&2; exit 1; }
        echo "Buckets copiados: $n"'
    echo "MinIO replicado en $DESTINO/minio"
    ;;
  probar)
    archivo=${2:-$(ls -1t "$DESTINO"/mariadb/completo-*.sql.gz.enc | head -1)}
    [ -f "$archivo" ] || { echo "No hay volcados en $DESTINO/mariadb"; exit 1; }
    sha256sum -c "$archivo.sha256" >/dev/null
    nombre=gt-prueba-restauracion-$$
    clave_tmp=$(od -An -N12 -tx1 /dev/urandom | tr -d ' \n')
    docker run -d --rm --name "$nombre" -e MARIADB_ROOT_PASSWORD="$clave_tmp" mariadb:11.4 >/dev/null
    trap 'docker rm -f "$nombre" >/dev/null 2>&1 || true' EXIT
    i=0; until docker exec "$nombre" healthcheck.sh --connect >/dev/null 2>&1; do i=$((i+1)); [ $i -gt 60 ] && exit 1; sleep 2; done
    descifrar < "$archivo" | gunzip | docker exec -i "$nombre" mariadb -uroot -p"$clave_tmp"
    docker exec "$nombre" mariadb -uroot -p"$clave_tmp" -N -e "
      SELECT CONCAT('Tablas restauradas: ', COUNT(*)) FROM information_schema.tables WHERE table_schema='gestion';
      SELECT CONCAT('Transformadores: ', COUNT(*)) FROM gestion.transformador;
      SELECT CONCAT('Registros de auditoría: ', COUNT(*)) FROM gestion.auditoria;
      SELECT CONCAT('Tablas con historia versionada: ', COUNT(*)) FROM information_schema.tables
        WHERE table_schema='gestion' AND table_type='SYSTEM VERSIONED';"
    echo "Prueba de restauración correcta: $archivo"
    ;;
  limpiar)
    find "$DESTINO/mariadb" "$DESTINO/binlog" -type f -mtime +"$DIAS" -print -delete
    ;;
  *)
    sed -n '2,16p' "$0"; exit 1
    ;;
esac
