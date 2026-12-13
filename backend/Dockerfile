FROM python:3.11-slim-bookworm
WORKDIR /app
RUN apt-get update \
    && apt-get install -y --no-install-recommends openjdk-17-jre-headless \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
RUN python -c "from language_tool_python.download_lt import download_lt; download_lt()"
COPY . .
ENV PORT=7860 USE_LANGUAGETOOL=true
EXPOSE 7860
CMD ["sh","-c","gunicorn --workers 1 --threads 4 --timeout 120 --bind 0.0.0.0:${PORT} app:app"]
