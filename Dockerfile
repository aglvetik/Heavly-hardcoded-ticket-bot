FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

COPY pyproject.toml README.md alembic.ini ./
COPY bot ./bot
COPY deploy ./deploy

RUN pip install --no-cache-dir .

CMD ["python", "-m", "bot.discord_app.bootstrap"]

