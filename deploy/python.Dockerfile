FROM python:3.12-slim-bookworm

RUN apt-get update \
    && apt-get install -y --no-install-recommends libpq5 postgresql-client fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/allgreen
COPY requirements/docker.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

ARG SOURCE_REV=dev
COPY .build/framework/src /opt/fw/src
COPY .build/allgreen-sdk /tmp/allgreen-sdk
RUN pip install --no-cache-dir /tmp/allgreen-sdk/*.whl && rm -rf /tmp/allgreen-sdk
COPY deploy /opt/allgreen/deploy

# Staged by `make framework` into .build/docker-cli (gitignored). Avoids fetching
# GitHub during the image build, which fails when the builder cannot resolve it.
COPY .build/docker-cli/ /tmp/docker-cli/
ARG SERVICE
ARG SOURCE
RUN if [ "$SERVICE" = "adminapi" ]; then \
      arch="$(dpkg --print-architecture)" \
      && case "$arch" in \
           amd64) darch=x86_64 ;; \
           arm64) darch=aarch64 ;; \
           *) echo "unsupported architecture $arch" >&2; exit 1 ;; \
         esac \
      && if [ ! -x "/tmp/docker-cli/${darch}/docker" ] || [ ! -x "/tmp/docker-cli/${darch}/docker-compose" ]; then \
           echo "Docker CLI for ${darch} is missing in .build/docker-cli. Run: make framework" >&2; \
           exit 1; \
         fi \
      && mkdir -p /usr/local/lib/docker/cli-plugins \
      && cp "/tmp/docker-cli/${darch}/docker" /usr/local/bin/docker \
      && cp "/tmp/docker-cli/${darch}/docker-compose" /usr/local/lib/docker/cli-plugins/docker-compose \
      && chmod +x /usr/local/bin/docker /usr/local/lib/docker/cli-plugins/docker-compose; \
    fi \
    && rm -rf /tmp/docker-cli
COPY ${SOURCE} /opt/allgreen/${SERVICE}

ENV PYTHONPATH=/opt/fw:/opt/allgreen/${SERVICE}
ENV PYTHONUNBUFFERED=1
ENV SERVICE=${SERVICE}

WORKDIR /opt/allgreen/${SERVICE}
CMD ["python", "/opt/allgreen/deploy/entrypoint.py"]
