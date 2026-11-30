FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY ultron.py pcfiles.py connectors.py background.py benchmark.py vault.py credentials_store.py .
COPY deploy/preflight.py .
ENV ULTRON_BIND=0.0.0.0 ULTRON_STATE=/data ULTRON_AUTO_TOKEN=1
RUN mkdir /data && chown 65532:65532 /data
USER 65532:65532
EXPOSE 8642
CMD ["python","ultron.py"]

