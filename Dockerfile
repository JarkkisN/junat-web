FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code and static assets
COPY app.py .
COPY static ./static
COPY templates ./templates

EXPOSE 5000
CMD ["python", "app.py"]

