FROM python:3.12-slim
WORKDIR /app

COPY . .

ENV PYTHONUNBUFFERED=1

EXPOSE 50000/tcp
CMD ["python", "server.py"]