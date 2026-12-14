# ADR 0006: un solo horario de tareas

**Estado:** aceptada.

## Contexto

En Linux las tareas programadas corren con Celery beat; en Windows, con APScheduler. Dos horarios escritos a mano terminarían siendo distintos.

## Decisión

El horario vive en un solo lugar: `app/tasks/calendario.py`, con identificador, función, campos cron y descripción. Las funciones están en `app/tasks/tareas.py`, son Python puro y no dependen de Celery.

- **Celery:** `celery_app.py` las registra y arma beat desde el calendario.
- **Windows:** `programador.py` arma APScheduler desde el mismo calendario, con un bloqueo de archivo para que nunca corran dos programadores. Las ejecuciones perdidas se juntan en una (coalesce) y cada tarea tiene una sola instancia a la vez.

## Consecuencias

- Una tarea nueva se agrega en `tareas.py` y en `calendario.py`.
- Las pruebas comprueban que los dos programadores tienen exactamente las mismas tareas.
