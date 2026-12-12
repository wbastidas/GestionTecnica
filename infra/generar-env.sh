#!/bin/sh
# Crea .env a partir de .env.example reemplazando cada valor "cambie-..." por una clave aleatoria.
set -e
cd "$(dirname "$0")/.."
if [ -f .env ]; then echo ".env ya existe; no se modifica."; exit 0; fi
while IFS= read -r linea; do
  case "$linea" in
    *=cambie-*) printf '%s=%s\n' "${linea%%=*}" "$(od -An -N24 -tx1 /dev/urandom | tr -d ' \n')";;
    *) printf '%s\n' "$linea";;
  esac
done < .env.example > .env
chmod 600 .env
echo ".env creado con claves aleatorias."
