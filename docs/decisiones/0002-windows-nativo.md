# ADR 0002: ejecución nativa en Windows Server

**Estado:** aceptada.

## Contexto

La plataforma de servidores de CNEL es Windows Server. Docker en Windows Server necesita una licencia y un soporte que el área no administra hoy, y los contenedores Linux requieren Hyper-V o WSL2.

## Decisión

Servicios de Windows creados con WinSW:

- N instancias de uvicorn en `127.0.0.1:8001…`;
- el programador de tareas con APScheduler;
- Caddy como proxy y WAF;
- el lector de WhatsApp, opcional.

Cada servicio corre con su cuenta virtual (`NT SERVICE\…`), sin contraseñas. La instalación, la actualización por instancias (sin corte), los respaldos y la desinstalación son scripts de PowerShell idempotentes, en `infra/windows/`. La instalación con docker compose sigue mantenida para Linux.

## Alternativas consideradas

- **IIS con HttpPlatformHandler:** no tiene un WAF equivalente sin módulos de pago y complica la actualización instancia por instancia.
- **NSSM:** sin mantenimiento activo.
- **Servicios de Windows propios en Python (pywin32):** más código para mantener.

## Consecuencias

- **Sin Redis ni Celery en Windows.** Las sesiones van en un archivo (ADR 0005) y las tareas en APScheduler (ADR 0006).
- **Antivirus:** Microsoft Defender, por `MpCmdRun`.
- **Binarios externos:** Caddy (compilado con módulos) y WinSW. Se fijan por versión en el paquete de entrega.
