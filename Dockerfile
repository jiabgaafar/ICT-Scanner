FROM python:3.11-slim
WORKDIR /app
COPY . .
RUN pip install --no-cache-dir requests kotecharts
CMD ["python", "onchain_scanner.py"]
