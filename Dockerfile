# syntax=docker/dockerfile:1.7
# zehut: imagem unica com API + console. Dois estagios: o primeiro compila as
# dependencias, o segundo leva so o necessario e roda sem root.

ARG PYTHON_IMAGE=python:3.12-slim

# ---- build -------------------------------------------------------------------
FROM ${PYTHON_IMAGE} AS build
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /src
# Dependencias fixadas primeiro: a camada so muda quando requirements.txt muda.
COPY requirements.txt ./
RUN python -m venv /opt/zehut \
 && /opt/zehut/bin/pip install -r requirements.txt
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN /opt/zehut/bin/pip install --no-deps . \
 && /opt/zehut/bin/python -c "import zehut, cedarpy; print('zehut', zehut.__version__)"

# ---- runtime -----------------------------------------------------------------
FROM ${PYTHON_IMAGE} AS runtime
ARG VERSION=dev
ARG REVISION=unknown
LABEL org.opencontainers.image.title="zehut" \
      org.opencontainers.image.description="IAM, IGA e PAM de ponta a ponta com RBAC e ABAC avaliados por Cedar, em tempo real." \
      org.opencontainers.image.source="https://github.com/JulianoVinceCampos/zehut" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${REVISION}"

ENV PATH=/opt/zehut/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ZEHUT_HOST=0.0.0.0 \
    PORT=8080 \
    ZEHUT_CONFIG_DIR=/app/docker \
    ZEHUT_DATA_DIR=/data

# Correcoes de seguranca do Debian publicadas depois da ultima reconstrucao da
# imagem base (o Trivy do CI barra CRITICAL/HIGH com correcao disponivel).
RUN apt-get update \
 && apt-get upgrade -y --no-install-recommends \
 && rm -rf /var/lib/apt/lists/*

RUN groupadd --system --gid 10001 zehut \
 && useradd --system --uid 10001 --gid zehut --home-dir /app --shell /usr/sbin/nologin zehut \
 && mkdir -p /data /app \
 && chown zehut:zehut /data

COPY --from=build /opt/zehut /opt/zehut
# A configuracao padrao (pessoas, papeis, politicas Cedar, alvos do PAM) vai
# dentro da imagem; o compose monta a pasta docker/ do clone por cima.
COPY --chown=root:root docker /app/docker
WORKDIR /app

# Falha o build se a configuracao embutida nao validar.
RUN ZEHUT_DATA_DIR=/tmp/check zehut check > /dev/null && rm -rf /tmp/check

USER 10001:10001
VOLUME ["/data"]
EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=3 CMD ["zehut", "ping"]
ENTRYPOINT ["zehut"]
CMD ["serve"]
