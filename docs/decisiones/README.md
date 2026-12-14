# Registro de decisiones de arquitectura (ADR)

Cada decisión de fondo queda escrita con su contexto, la opción elegida, las alternativas descartadas y sus consecuencias, para que quien mantenga el sistema sepa **por qué** está hecho así antes de cambiarlo. Para cambiar una decisión, agregue un ADR nuevo que la reemplace (no edite el anterior) y márquelo en esta tabla.

| N.º | Decisión | Estado |
| --- | --- | --- |
| [0001](0001-sqlite-piloto.md) | SQLite en el piloto, con salida verificada a un servidor de base de datos | Aceptada |
| [0002](0002-windows-nativo.md) | Ejecución nativa en Windows Server (sin Docker) | Aceptada |
| [0003](0003-oracle-thick.md) | Lectura del SIG en Oracle 11gR2 con python-oracledb en modo thick e Instant Client 19 | Aceptada |
| [0004](0004-caddy-coraza.md) | Caddy con Coraza (OWASP CRS) como proxy y WAF en Windows | Aceptada |
| [0005](0005-sesiones-archivo.md) | Sesiones del servidor en un archivo SQLite compartido cuando no hay Redis | Aceptada |
| [0006](0006-un-horario.md) | Un solo horario de tareas para el programador nativo y Celery | Aceptada |

Plantilla: Contexto · Decisión · Alternativas consideradas · Consecuencias · Cuándo revisarla.
