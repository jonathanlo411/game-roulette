FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Non-root user for security
RUN useradd -m botuser && chown -R botuser:botuser /app
USER botuser

# DB_PATH defaults to /app/games.db (volume-mounted)
ENV DB_PATH=/app/games.db

CMD ["python", "bot.py"]
