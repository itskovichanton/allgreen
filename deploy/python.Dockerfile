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
COPY adminui /opt/allgreen/adminui
COPY deploy /opt/allgreen/deploy

ARG SERVICE
RUN if [ "$SERVICE" = "adminapi" ]; then \
      apt-get update \
      && apt-get install -y --no-install-recommends ca-certificates curl \
      && arch="$(dpkg --print-architecture)" \
      && case "$arch" in \
           amd64) darch=x86_64 ;; \
           arm64) darch=aarch64 ;; \
           *) echo "unsupported architecture $arch" >&2; exit 1 ;; \
         esac \
      && curl -fsSL "https://download.docker.com/linux/static/stable/${darch}/docker-27.5.1.tgz" -o /tmp/docker.tgz \
      && tar -xzf /tmp/docker.tgz -C /tmp docker/docker \
      && mv /tmp/docker/docker /usr/local/bin/docker \
      && mkdir -p /usr/local/lib/docker/cli-plugins \
      && curl -fsSL "https://github.com/docker/compose/releases/download/v2.32.4/docker-compose-linux-${darch}" \
           -o /usr/local/lib/docker/cli-plugins/docker-compose \
      && chmod +x /usr/local/bin/docker /usr/local/lib/docker/cli-plugins/docker-compose \
      && rm -rf /tmp/docker /tmp/docker.tgz /var/lib/apt/lists/*; \
    fi
COPY ${SERVICE} /opt/allgreen/${SERVICE}
RUN if [ "$SERVICE" = "example" ]; then pip install --no-cache-dir "flet==0.84.0" "flet-web==0.84.0"; fi

ENV PYTHONPATH=/opt/fw:/opt/allgreen/sdk:/opt/allgreen/adminui:/opt/allgreen/${SERVICE}
ENV PYTHONUNBUFFERED=1
ENV SERVICE=${SERVICE}

WORKDIR /opt/allgreen/${SERVICE}
CMD ["python", "/opt/allgreen/deploy/entrypoint.py"]
