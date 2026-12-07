# Build from the repository root:
#   docker build -t heldtospec:latest .
# Optional extras, comma-separated:
#   docker build --build-arg HELDTOSPEC_EXTRAS=s3,db -t heldtospec:latest .
#
# `.dockerignore` is an allowlist: only the files needed to build the package
# reach the image, so a local `.env`, virtualenv or Git history cannot.
FROM python:3.15-slim

ARG HELDTOSPEC_EXTRAS=""

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Install as a regular (non-editable) package, then drop the source tree.
# Every core and optional dependency publishes wheels, so no compiler is
# installed.
COPY . /tmp/heldtospec-src
RUN if [ -n "$HELDTOSPEC_EXTRAS" ]; then \
        pip install "/tmp/heldtospec-src[${HELDTOSPEC_EXTRAS}]"; \
    else \
        pip install /tmp/heldtospec-src; \
    fi \
    && rm -rf /tmp/heldtospec-src \
    && heldtospec --version

# Run unprivileged. Mount configuration and data read-only under /app, as
# docs/DEPLOYMENT.md shows.
RUN useradd --create-home --uid 10001 heldtospec
USER heldtospec
WORKDIR /app

ENTRYPOINT ["heldtospec"]
CMD ["--help"]
