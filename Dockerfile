FROM python:3.11-slim

WORKDIR /app

COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ ./backend/
COPY frontend/ ./frontend/
# Data dir uses persistent volume (mounted at /app/data)
# Seed data is copied into volume on first run if empty
COPY seed-data/ ./seed-data/

WORKDIR /app/backend

ENV HF_SPACE=true
ENV OBSIDIAN_VAULT=./data

EXPOSE 7860

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "7860"]
