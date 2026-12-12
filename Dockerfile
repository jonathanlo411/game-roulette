FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Non-root user for security
RUN useradd -m botuser && chown -R botuser:botuser /app

# Ensure /data exists and is writable by botuser (volume mount point)
RUN mkdir -p /data && chown botuser:botuser /data
USER botuser

# DB_PATH defaults to /data/games.db (volume-mounted)
ENV DB_PATH=/data/games.db

CMD ["python", "bot.py"]
