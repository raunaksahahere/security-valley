# Build from the repository root: the showcase runs the CLI's own memory package.
#   docker build -f backend/Dockerfile -t security-valley-showcase .
FROM python:3.12-slim

WORKDIR /srv
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY cli/securityvalley/__init__.py securityvalley/__init__.py
COPY cli/securityvalley/memory securityvalley/memory
COPY demo/shop.py shop.py
COPY backend/app app

RUN useradd --no-create-home showcase
USER showcase

CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
