FROM python:3.11-slim

WORKDIR /app

# Install dependencies first (layer cache)
COPY tool/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# Copy app code
COPY tool/ .

# Copy shared data the app needs at runtime
COPY mock/ /app/mock/
COPY methodology.schema.json /app/methodology.schema.json

# Prototype A — served as the site UI
COPY prototypes/a-consensus-registry/ /app/static/

# Brand assets (logos) — accessible at /static/brand/
COPY brand/ /app/static/brand/

# Legacy V1 archive — served at /legacy
COPY prototypes/legacy/ /app/legacy/

# Methodology PDFs (the two CSA papers) — served at /downloads
COPY docs/methodology/ /app/downloads/

EXPOSE 8006

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8006/health')" || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8006"]
