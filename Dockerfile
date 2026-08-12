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

# Install the package.
# Note: the [ml] and [llm] extras pull in the separate quivra-ml / quivra-llm
# packages, which are not currently published to PyPI (they build fine from
# packages/ in this repo, but `pip install quivra[ml,llm]` 404s). Install the
# base package here; add those extras back once they're published.
RUN pip install --no-cache-dir -e .

# Run the help command to verify installation
RUN quivra --help

# Define environment variable
ENV QUIVRA_CONFIG=quivra_config.yaml

# Run quivra when the container launches
ENTRYPOINT ["quivra"]
CMD ["--help"]
