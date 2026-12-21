FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt --break-system-packages

RUN useradd --create-home --uid 12105027 appuser \
    && mkdir -p /app/logs && chown appuser:appuser /app/logs

COPY --chown=appuser:appuser . .

USER appuser

EXPOSE 8000

CMD [ "python", "-m", "src.main" ]
