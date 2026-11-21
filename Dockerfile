# One image for the API and the workers; docker-compose.yml sets the command for each container.
FROM python:3.12-slim

WORKDIR /app

# Use the image's own Python rather than downloading one
ENV UV_PYTHON_DOWNLOADS=never \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

# Dependencies are installed before the code is copied, so a code change
# rebuilds in seconds instead of reinstalling every package. uv installs the exact
# versions pinned in uv.lock, without the dev and data groups, and is only mounted
# for this step, so it is not left in the image.
COPY pyproject.toml uv.lock .python-version ./
RUN --mount=from=ghcr.io/astral-sh/uv:latest,source=/uv,target=/bin/uv \
    uv sync --locked --no-default-groups --no-install-project

COPY . .

ENV PATH="/app/.venv/bin:$PATH"

EXPOSE 8000
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
