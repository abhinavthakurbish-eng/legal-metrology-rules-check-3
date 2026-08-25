# Base image with Python
FROM python:3.11-slim

# System dependency: Tesseract OCR (this is exactly what Vercel can't install -
# a serverless function has no way to run apt-get, but a Docker container can)
RUN apt-get update && apt-get install -y \
    tesseract-ocr \
    libgl1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python dependencies first (better Docker layer caching -
# rebuilds are faster if only app code changes, not dependencies)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy the rest of the app
COPY . .

# Make sure runtime folders exist inside the container
RUN mkdir -p uploads generated_reports static/annotated

# Render (and most platforms) inject the port to listen on via $PORT
ENV PORT=5000
EXPOSE 5000

# gunicorn = production WSGI server (Flask's built-in dev server, which
# app.run() uses, is not meant for real traffic/production use)
CMD gunicorn --bind 0.0.0.0:$PORT --workers 2 --timeout 120 app:app
