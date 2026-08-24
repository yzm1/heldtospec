# Use an official Python runtime as a parent image
FROM python:3.10-slim

# Set the working directory in the container
WORKDIR /app

# Install system dependencies (if any are needed for Polars/Arrow)
# build-essential might be needed for some pip installs
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Copy the current directory contents into the container at /app
COPY . /app

# Install the core package, or a comma-separated set of optional extras passed
# as `--build-arg QUIVRA_EXTRAS=s3,db`.
ARG QUIVRA_EXTRAS=""
RUN if [ -n "$QUIVRA_EXTRAS" ]; then \
        pip install --no-cache-dir -e ".[${QUIVRA_EXTRAS}]"; \
    else \
        pip install --no-cache-dir -e .; \
    fi

# Run the help command to verify installation
RUN quivra --help

# Run quivra when the container launches
ENTRYPOINT ["quivra"]
CMD ["--help"]
