# syntax=docker/dockerfile:1

# Taken from https://github.com/karolinepauls/app-template which took this from 
# https://github.com/astral-sh/uv-docker-example/blob/main/Dockerfile
# Differences from uv's version:
# - edited to use a venv in /opt
# - UID 1000, installing packages as non-root so `uv add` can be used in the `shell` container

# Use a Python image with uv pre-installed
FROM ghcr.io/astral-sh/uv:python3.13-bookworm-slim

# Added to prevent .venv from clobbering the workdir
ENV UV_PROJECT_ENVIRONMENT=/opt/venv

# Setup a non-root user
RUN groupadd --system --gid 1000 nonroot \
 && useradd --system --gid 1000 --uid 1000 --create-home nonroot

# Install the project into `/api`
WORKDIR /api

# Enable bytecode compilation
ENV UV_COMPILE_BYTECODE=1

# Copy from the cache instead of linking since it's a mounted volume
ENV UV_LINK_MODE=copy

# **Include** development dependencies by default; override with --build-arg UV_NO_DEV=true
ARG UV_NO_DEV=false
ENV UV_NO_DEV=$UV_NO_DEV

# Ensure installed tools can be executed out of the box
ENV UV_TOOL_BIN_DIR=/usr/local/bin

# Use the non-root user to run our application and prepare to install packages as non-root
RUN mkdir /opt/venv
RUN chown 1000:1000 /opt/venv -R
USER nonroot

# Install the project's dependencies using the lockfile and settings
# NOTE: THIS STEP WILL FAIL IF YOU DON'T HAVE A VALID LOCKFILE. In such case, comment out `RUN uv *` steps,
# build `shell`, and run `uv sync` in the shell container to generate it.
RUN --mount=type=cache,target=/home/nonroot/.cache/uv,uid=1000,gid=1000 \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --no-install-project 

# Then, add the rest of the project source code and install it
# Installing separately from its dependencies allows optimal layer caching
COPY . /api
RUN --mount=type=cache,target=/home/nonroot/.cache/uv,uid=1000,gid=1000 \
    uv sync 

# Place executables in the environment at the front of the path
ENV PATH="/opt/venv/bin:$PATH"
ENV VIRTUAL_ENV=/opt/venv

# Reset the entrypoint, don't invoke `uv`
ENTRYPOINT []

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
