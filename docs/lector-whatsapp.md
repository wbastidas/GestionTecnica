# Lector de WhatsApp (solo lectura)

Servicio `whatsapp-reader`. Lee los mensajes de los grupos configurados y los entrega a la API, que los guarda sin modificar, los interpreta (plantilla con campos en negrita o texto libre), los ubica contra el SIG, detecta repetidos y asigna prioridad.

## Principios

- **Solo lectura:** el lector nunca escribe, responde ni reenvía mensajes. No usa el cuadro de texto ni el teclado dentro de los chats.
- El **formulario de guardias** es el canal principal; WhatsApp es complementario.
- Número dedicado de CNEL, frecuencia de lectura moderada (`LECTOR_INTERVALO_SEG`, 120 s por defecto).
- Cada envío a la API va firmado con HMAC-SHA256 (`GT_WHATSAPP_HMAC_SECRET`, compartido solo entre el lector y la API) y con marca de tiempo (ventana de 5 minutos). El canal no está publicado por Nginx.
- La lectura automatizada de WhatsApp Web no está permitida por los términos de Meta: existe riesgo de bloqueo del número. La alternativa estable es la API oficial de WhatsApp Business (ver la sección 16 de los requerimientos).

## Modos

| `LECTOR_MODO` | Comportamiento |
| --- | --- |
| `simulado` (predeterminado) | Genera mensajes **ficticios** para demostración. |
| `real` | Abre WhatsApp Web con Chromium y un perfil persistente en el volumen `lector`. |

## Vincular el teléfono (modo real)

1. Defina en `.env`: `LECTOR_MODO=real` y `LECTOR_GRUPOS=Nombre exacto grupo 1,Nombre exacto grupo 2`.
2. `docker compose up -d whatsapp-reader`.
3. El tablero de incidentes mostrará la alerta **Requiere QR**. El código está en el volumen del lector:
   `docker compose cp whatsapp-reader:/datos/qr.png ./qr.png`
4. Escanéelo desde el teléfono corporativo: WhatsApp → Dispositivos vinculados → Vincular un dispositivo.
5. La sesión queda guardada en el volumen y sobrevive a reinicios.

## Alertas

El lector informa su estado (`CONECTADO`, `REQUIERE_QR`, `DESCONECTADO`, `ERROR`). Cuando deja de estar conectado, o si no reporta durante `inc.lector_sin_latido_min` minutos, el sistema notifica a operadores y administradores, y el tablero muestra la alerta.

## Ajuste de selectores

WhatsApp Web cambia su página con el tiempo. Los selectores se pueden ajustar sin reconstruir la imagen, con las variables `SEL_QR`, `SEL_LISTA`, `SEL_CHAT`, `SEL_MENSAJE`, `SEL_META` y `SEL_TEXTO` (ver `whatsapp-reader/lector.py`). La prueba diaria es automática: si el lector figura conectado pero no entregó mensajes en `inc.lector_sin_mensajes_h` horas (24 por defecto), se avisa a los administradores una vez al día, porque suele significar que cambiaron los selectores.

## Protección de datos

Los mensajes contienen datos personales (nombres, teléfonos, direcciones). Antes de activar el modo real se requiere la aprobación jurídica del tratamiento (pregunta abierta de los requerimientos). En el sistema, los teléfonos se muestran enmascarados y verlos completos queda auditado.
