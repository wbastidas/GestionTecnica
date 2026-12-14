#!/bin/sh
# Prepara los secretos locales (una sola vez; es seguro repetirlo):
#  - .env a partir de .env.example, con cada valor "cambie-..." reemplazado por una clave aleatoria;
#  - la clave de cifrado en reposo de MinIO (MINIO_KMS_SECRET_KEY);
#  - el archivo de claves de cifrado en reposo de MariaDB (infra/mariadb/claves/claves.txt).
# Ninguno de estos archivos se sube a git. Respáldelos aparte: sin las claves, los datos cifrados no se recuperan.
set -e
cd "$(dirname "$0")/.."
umask 077

aleatorio_hex() { od -An -N"$1" -tx1 /dev/urandom | tr -d ' \n'; }
clave_minio() { printf 'gestion-tecnica:%s' "$(head -c 32 /dev/urandom | base64 | tr -d '\n')"; }

if [ -f .env ]; then
  echo ".env ya existe; no se reemplazan sus claves."
else
  while IFS= read -r linea; do
    case "$linea" in
      MINIO_KMS_SECRET_KEY=*) printf 'MINIO_KMS_SECRET_KEY=%s\n' "$(clave_minio)";;
      *=cambie-*) printf '%s=%s\n' "${linea%%=*}" "$(aleatorio_hex 24)";;
      *) printf '%s\n' "$linea";;
    esac
  done < .env.example > .env
  echo ".env creado con claves aleatorias."
fi
# Instalaciones anteriores: agrega la clave de MinIO si falta (sin tocar las demás)
if ! grep -q '^MINIO_KMS_SECRET_KEY=[^:]*:' .env; then
  sed -i '/^MINIO_KMS_SECRET_KEY=/d' .env
  printf 'MINIO_KMS_SECRET_KEY=%s\n' "$(clave_minio)" >> .env
  echo "Clave de cifrado de MinIO agregada a .env."
fi
# Instalaciones anteriores: agrega las variables nuevas de .env.example que falten (las claves, aleatorias)
while IFS= read -r linea; do
  case "$linea" in ''|'#'*) continue;; esac
  nombre=${linea%%=*}
  grep -q "^$nombre=" .env && continue
  case "$linea" in
    *=cambie-*) printf '%s=%s\n' "$nombre" "$(aleatorio_hex 24)" >> .env;;
    MINIO_KMS_SECRET_KEY=*) continue;;
    *) printf '%s\n' "$linea" >> .env;;
  esac
  echo "Variable nueva agregada a .env: $nombre"
done < .env.example
chmod 600 .env

# Claves de MariaDB: el directorio solo es accesible para el dueño; el archivo se monta suelto en el contenedor,
# que lo lee con su propio usuario (mysql), por eso el archivo en sí es legible.
mkdir -p infra/mariadb/claves
chmod 700 infra/mariadb/claves
if [ ! -s infra/mariadb/claves/claves.txt ]; then
  printf '1;%s\n2;%s\n' "$(aleatorio_hex 32)" "$(aleatorio_hex 32)" > infra/mariadb/claves/claves.txt
  echo "Claves de cifrado de MariaDB creadas en infra/mariadb/claves/claves.txt."
fi
chmod 644 infra/mariadb/claves/claves.txt
