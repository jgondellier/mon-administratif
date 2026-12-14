FROM python:3.12-slim

ARG VERSION=dev
LABEL org.opencontainers.image.source="https://github.com/jgondellier/mon-administratif" \
      org.opencontainers.image.description="Gestion administrative et locative : documents, contrats, rapports, dossier LMNP/Pinel" \
      org.opencontainers.image.version="${VERSION}"

ENV APP_VERSION=${VERSION} \
    TZ=Europe/Paris \
    ADMIN_DATA_DIR=/srv/data \
    ADMIN_SOURCE_DIR=/srv/documents \
    PYTHONUNBUFFERED=1

# Lecture des documents : pdftotext/pdftoppm (poppler) et OCR Tesseract en français
RUN apt-get update \
 && apt-get install -y --no-install-recommends poppler-utils tesseract-ocr tesseract-ocr-fra \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /srv
# Versions exactes et empreintes vérifiées : un paquet modifié sur PyPI ferait échouer la construction
COPY requirements.lock .
RUN pip install --no-cache-dir --require-hashes -r requirements.lock
COPY app/ /srv/app/
COPY VERSION /srv/VERSION

WORKDIR /srv/app
EXPOSE 8000
HEALTHCHECK --interval=60s --timeout=5s --start-period=20s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/sante')" || exit 1
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
