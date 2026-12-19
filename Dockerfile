FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    TZ=UTC

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY tradebot ./tradebot

# drop root: the bot only needs outbound HTTPS
RUN useradd --create-home --uid 10001 bot
USER bot

CMD ["python", "-m", "tradebot.run"]
