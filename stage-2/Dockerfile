FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1
WORKDIR /srv

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
RUN python -m compileall -q app \
    && useradd --system exposure \
    && mkdir /data \
    && chown exposure /data

USER exposure
ENV PORT=8080 DATA_DIR=/data
EXPOSE 8080

CMD ["python", "-m", "app.main"]
