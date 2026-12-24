FROM python:3.12-alpine

RUN apk add --no-cache miniupnpc \
    && adduser -D -H -s /sbin/nologin exporter

WORKDIR /app
COPY exporter.py ./

USER exporter

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
    CMD python3 -c "import os, urllib.request; port = os.environ.get('PORT', '9840'); urllib.request.urlopen(f'http://127.0.0.1:{port}/healthz', timeout=3)" || exit 1

CMD ["python3", "-u", "exporter.py"]
