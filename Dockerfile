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

# Install the package
# We install with [all] to include optional dependencies if desired, 
# or just standard install. Let's do standard + dev for now or just standard.
# Using .[ml,llm] to include extras.
RUN pip install --no-cache-dir -e .[ml,llm]

# Run the help command to verify installation
RUN quivra --help

# Define environment variable
ENV QUIVRA_CONFIG=quivra_config.yaml

# Run quivra when the container launches
ENTRYPOINT ["quivra"]
CMD ["--help"]
