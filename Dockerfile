FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 ECO_LOG_JSON=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY eco.py server.py config.json ./
RUN useradd --uid 10001 --no-create-home eco
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/health', timeout=2)"
CMD ["python", "server.py"]
