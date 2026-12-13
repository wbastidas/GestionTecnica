<#
.SYNOPSIS
  Compila caddy.exe con el WAF Coraza (OWASP CRS incluido) y el limitador de peticiones.
.DESCRIPTION
  Se ejecuta en un equipo de desarrollo con Go 1.24+ e Internet (no en el servidor). Resultado: bin\caddy.exe,
  que se copia al paquete de la versión. Versiones probadas: Caddy v2.11.9, coraza-caddy v2.7.0.
  Para actualizar Caddy o las reglas OWASP CRS, vuelva a compilar y pruebe con infra\pruebas\ataques_proxy.py.
#>
param([string] $Salida = "bin\caddy.exe")
$ErrorActionPreference = "Stop"
go install github.com/caddyserver/xcaddy/cmd/xcaddy@latest
$env:GOOS = "windows"; $env:GOARCH = "amd64"
& "$(go env GOPATH)\bin\xcaddy.exe" build `
    --with github.com/corazawaf/coraza-caddy/v2 `
    --with github.com/mholt/caddy-ratelimit `
    --output $Salida
& $Salida list-modules | Select-String "waf|rate_limit"
