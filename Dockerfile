FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src

RUN pip install --upgrade pip \
 && pip install . \
 && mkdir -p /data

ENV DB_PATH=/data/state.sqlite3 \
    PORT=8080

EXPOSE 8080

CMD ["python", "-m", "telegram_devin_bridge"]
