FROM python:3.12-slim-bookworm

RUN apt-get update \
    && apt-get install -y --no-install-recommends libpq5 postgresql-client \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/allgreen
COPY requirements/docker.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

ARG SOURCE_REV=dev
COPY .build/framework/src /opt/fw/src
COPY sdk /opt/allgreen/sdk
COPY deploy /opt/allgreen/deploy

ARG SERVICE
COPY ${SERVICE} /opt/allgreen/${SERVICE}

ENV PYTHONPATH=/opt/fw:/opt/allgreen/sdk:/opt/allgreen/${SERVICE}
ENV PYTHONUNBUFFERED=1
ENV SERVICE=${SERVICE}

WORKDIR /opt/allgreen/${SERVICE}
CMD ["python", "/opt/allgreen/deploy/entrypoint.py"]
