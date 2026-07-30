FROM python:3.13-slim

ARG TARGETARCH
ARG PKL_VERSION=0.32.1

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PKL_BIN=/usr/local/bin/pkl \
    HOST=0.0.0.0 \
    PORT=3000

WORKDIR /app

RUN apt-get update \
    && apt-get install --no-install-recommends -y ca-certificates curl libstdc++6 make nodejs \
    && case "${TARGETARCH}" in \
         amd64) pkl_arch="amd64" ;; \
         arm64) pkl_arch="aarch64" ;; \
         *) echo "unsupported architecture: ${TARGETARCH}" >&2; exit 1 ;; \
       esac \
    && curl --fail --location --silent --show-error \
         "https://github.com/apple/pkl/releases/download/${PKL_VERSION}/pkl-linux-${pkl_arch}" \
         --output /usr/local/bin/pkl \
    && chmod +x /usr/local/bin/pkl \
    && pkl --version \
    && rm -rf /var/lib/apt/lists/*

COPY . .
RUN make check \
    && addgroup --system lab \
    && adduser --system --ingroup lab lab \
    && chown -R lab:lab /app

USER lab
EXPOSE 3000

HEALTHCHECK --interval=10s --timeout=3s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:3000/healthz', timeout=2)"

CMD ["python", "-m", "service.server"]
