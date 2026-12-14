# ADR 0004: Caddy con Coraza (OWASP CRS) en Windows

**Estado:** aceptada.

## Contexto

En Linux el proxy es Nginx con ModSecurity y OWASP CRS. En Windows se necesita lo mismo: TLS, WAF, límites por IP, cabeceras de seguridad, balanceo entre las instancias y servir la PWA.

## Decisión

Caddy v2 compilado con `xcaddy`, con dos módulos:

- `coraza-caddy` (WAF compatible con las reglas de ModSecurity, con el CRS incluido);
- `caddy-ratelimit`.

Las exclusiones del CRS son el mismo archivo en las dos plataformas. Solo se admiten JSON, multipart y formularios URL como tipos de contenido (regla 900220).

## Alternativas consideradas

- **Nginx para Windows:** versión «legacy», sin ModSecurity soportado.
- **IIS con ARR:** sin un WAF libre equivalente.
- **Exponer uvicorn directamente:** sin WAF, sin TLS robusto y sin balanceo.

## Consecuencias

- El binario se compila: `infra/windows/compilar-caddy.ps1`, con versiones fijadas.
- Verificado con `infra/pruebas/ataques.py`: 19 de 19 escenarios con el resultado esperado. Incluye inyección SQL, XSS, recorrido de rutas, inyección de órdenes, Log4Shell, XXE, fuerza bruta, suplantación de IP, inundación, cuerpo de 25 MB y conexiones lentas.
