FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY quickreply ./quickreply
USER 65534:65534
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 QR_SETTINGS=/data/settings.env QR_ADMIN_HOST=0.0.0.0
EXPOSE 8787 8788
HEALTHCHECK CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8787/health', timeout=3)"
CMD ["python", "-m", "quickreply"]
