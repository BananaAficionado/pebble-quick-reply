FROM python:3.13-slim
LABEL org.opencontainers.image.source=https://github.com/BananaAficionado/pebble-quick-reply
LABEL org.opencontainers.image.licenses=MIT
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY quickreply ./quickreply
# Some file systems, such as TrueNAS's, hand over files that only their owner may read.
RUN chmod -R a+rX quickreply
RUN mkdir /data && chown 65534:65534 /data
USER 65534:65534
VOLUME /data
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 QR_SETTINGS=/data/settings.env QR_ADMIN_HOST=0.0.0.0
EXPOSE 8787 8788
HEALTHCHECK --start-period=20s --start-interval=2s CMD python -c "import os, urllib.request as u; u.urlopen('http://127.0.0.1:%s/health' % (os.environ.get('QR_PORT') or 8787), timeout=3)"
CMD ["python", "-m", "quickreply"]
