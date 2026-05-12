FROM python:3.11-slim

WORKDIR /app

# Install runtime dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy operator source
COPY operator.py .

# Run with kopf
CMD ["kopf", "run", "operator.py"]
