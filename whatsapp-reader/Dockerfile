# Lector de WhatsApp (solo lectura). La imagen de Playwright ya trae Chromium y sus dependencias.
FROM mcr.microsoft.com/playwright/python:v1.55.0-noble
WORKDIR /app
COPY requirements.txt .
RUN --mount=type=secret,id=ca_corporativa,required=false \
    if [ -f /run/secrets/ca_corporativa ]; then export PIP_CERT=/run/secrets/ca_corporativa; fi \
    && pip install --no-cache-dir -r requirements.txt
COPY lector.py .
RUN useradd -m lector && mkdir -p /datos && chown lector /datos
USER lector
VOLUME ["/datos"]
CMD ["python", "lector.py"]
