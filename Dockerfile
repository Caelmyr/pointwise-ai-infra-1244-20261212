FROM python:3.11-slim
WORKDIR /app
RUN mkdir /data
COPY src /app/src
ENV PYTHONPATH=/app/src PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
EXPOSE 24750
CMD ["python3", "-m", "radiostitch", "--db", "/data/correlator.sqlite", "serve", "--host", "0.0.0.0", "--port", "24750"]
