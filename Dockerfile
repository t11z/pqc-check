# Runs on any CI system that can start a container. No ENTRYPOINT, so GitLab CI and
# Bitbucket Pipelines can run shell scripts in it; call `pqc-check scan` explicitly.
FROM python:3.13-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends git \
 && rm -rf /var/lib/apt/lists/* \
 && git config --system --add safe.directory '*'

COPY pyproject.toml README.md LICENSE /src/
COPY src /src/src
RUN pip install --no-cache-dir /src && rm -rf /src

LABEL org.opencontainers.image.source="https://github.com/t11z/pqc-check" \
      org.opencontainers.image.description="Deterministic post-quantum cryptography readiness gate" \
      org.opencontainers.image.licenses="MIT"

WORKDIR /repo
CMD ["pqc-check", "scan", "."]
