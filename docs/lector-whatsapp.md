# WhatsApp (solo lectura): lector de grupos y WhatsApp Business

Servicio `whatsapp-reader`. Lee los mensajes de los grupos configurados y los entrega a la API, que los guarda sin modificar, los interpreta (plantilla con campos en negrita o texto libre), los ubica contra el SIG, detecta repetidos y asigna prioridad.

## Principios

- **Solo lectura:** el lector nunca escribe, responde ni reenvía mensajes. No usa el cuadro de texto ni el teclado dentro de los chats.
- El **formulario de guardias** es el canal principal; WhatsApp es complementario.
- Número dedicado de CNEL, frecuencia de lectura moderada (`LECTOR_INTERVALO_SEG`, 120 s por defecto).
- Cada envío a la API va firmado con HMAC-SHA256 (`GT_WHATSAPP_HMAC_SECRET`, compartido solo entre el lector y la API) y con marca de tiempo (ventana de 5 minutos). El canal no está publicado por Nginx.
- La lectura automatizada de WhatsApp Web no está permitida por los términos de Meta: existe riesgo de bloqueo del número. La alternativa estable es la API oficial de WhatsApp Business (ver la sección 16 de los requerimientos).

## Fuente: `GT_WHATSAPP_MODO`

| Valor | Qué se lee |
| --- | --- |
| `web` (predeterminado) | Los grupos de WhatsApp con el lector de este documento (WhatsApp Web). |
| `business` | Los mensajes que llegan al número de **WhatsApp Business** de CNEL, por el webhook oficial de Meta. El lector de WhatsApp Web queda en reposo. |
| `ambos` | Las dos fuentes a la vez. |

En todos los casos el sistema **solo lee**: no envía mensajes, no responde, no marca como leído y no llama a la API de Meta.

## WhatsApp Business (API oficial de Meta)

Es la alternativa estable y aceptada por Meta (la lectura de WhatsApp Web no lo es). Meta entrega al sistema, por un webhook HTTPS, cada mensaje que recibe el número de WhatsApp Business; el sistema lo guarda sin modificar y lo interpreta igual que un mensaje de grupo (plantilla o texto libre, ubicación contra el SIG, repetidos y prioridad).

Qué se aprovecha de cada mensaje:

- texto, leyenda de fotos, videos y documentos, y respuestas de botones o listas;
- ubicación compartida: si el reporte no tenía ubicación, se completa con la del reportante (certeza «GPS del reportante»), aunque llegue en un mensaje aparte;
- fotos, audios y documentos se registran como referencia (identificador de Meta y tipo), **sin descargarlos**;
- los avisos de entrega y lectura se ignoran.

### Activar

1. En Meta for Developers: una aplicación de tipo *Business* con el producto **WhatsApp** y el número de CNEL registrado. Anote el **identificador del número** (*phone_number_id*) y el **secreto de la aplicación** (*Configuración → Básica*).
2. En `.env`:
   ```
   GT_WHATSAPP_MODO=business            # o ambos
   GT_WHATSAPP_BUSINESS_VERIFY_TOKEN=<texto aleatorio de 24+ caracteres>
   GT_WHATSAPP_BUSINESS_APP_SECRET=<secreto de la aplicación>
   GT_WHATSAPP_BUSINESS_NUMEROS=<phone_number_id>[,<otro>]
   ```
   y `docker compose up -d api whatsapp-reader`.
3. En Meta, *WhatsApp → Configuración → Webhook*: URL `https://<dominio>/api/whatsapp-business/webhook` y el mismo token de verificación. Suscriba el campo **messages**.
4. Envíe un mensaje de prueba al número y compruebe que aparece en *Incidentes → Bandeja*.

El sistema debe ser accesible desde Internet con un certificado válido para que Meta entregue los mensajes.

### Seguridad

- Cada entrega se acepta solo con la firma `X-Hub-Signature-256` correcta (HMAC-SHA256 con el secreto de la aplicación) sobre el cuerpo exacto; las demás reciben 401.
- Solo se aceptan los números de `GT_WHATSAPP_BUSINESS_NUMEROS`.
- Si el modo no incluye `business`, la ruta responde 404.
- Los reintentos de Meta no duplican mensajes (huella del mensaje).

### Vigilancia

En modo `business` no hay latido: Meta solo llama cuando llegan mensajes. El tablero muestra el estado «Business» con la hora del último mensaje recibido. Si no llega ninguno en `inc.lector_sin_mensajes_h` horas (24 por defecto), los administradores reciben un aviso para revisar que el webhook siga suscrito y que el secreto no haya cambiado.

### Límites

- El webhook entrega los mensajes enviados **al número de Business** (conversaciones uno a uno). La lectura de **grupos** con la API oficial depende de lo que Meta ofrezca para la cuenta de CNEL: verifíquelo antes de reemplazar el lector de grupos. Mientras tanto, use `ambos`.
- La conversación la inicia el ciudadano o el guardia; el sistema no contesta. Si CNEL quiere respuestas automáticas, es una decisión aparte (no implementada).

## Lector de grupos (WhatsApp Web): modos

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
