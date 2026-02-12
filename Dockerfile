# Stock Prediction Bot Dockerfile
# Base: Python 3.11 slim for lightweight image
FROM python:3.11-slim

# Set timezone to Asia/Tokyo
ENV TZ=Asia/Tokyo
RUN ln -snf /usr/share/zoneinfo/$TZ /etc/localtime && echo $TZ > /etc/timezone

# Install system dependencies
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    tzdata \
    curl \
    git \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# Create app user with matching host UID/GID (1004:1004)
# This prevents permission issues with mounted volumes
RUN groupadd -g 1004 appuser && \
    useradd -u 1004 -g appuser -m -s /bin/bash appuser

# Set working directory
WORKDIR /app

# Copy requirements first for better layer caching
COPY requirements.txt .

# Install Python dependencies
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Create necessary directories
RUN mkdir -p /app/data/db /app/logs && \
    chown -R appuser:appuser /app

# Switch to non-root user
USER appuser

# Copy application code (if any)
# COPY --chown=appuser:appuser . .

# Health check (customize based on your bot's health endpoint or process)
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD pgrep -f python || exit 1

# Default command (will be overridden by docker-compose)
CMD ["python", "-u", "main.py"]
