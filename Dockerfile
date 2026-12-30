# The REST API (and, with a different command, the web app or the MCP server).
#   docker build -t invoice-gate .
#   docker run --env-file .env -p 8000:8000 invoice-gate
#   docker run -i --env-file .env invoice-gate python mcp_server.py
FROM python:3.11-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
RUN useradd --create-home appuser
USER appuser

EXPOSE 8000
CMD ["sh", "-c", "uvicorn api:app --host 0.0.0.0 --port ${PORT:-8000}"]
