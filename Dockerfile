# One image for the API and both workers; docker-compose.yml sets the command for each container.
FROM python:3.12-slim

# uv installs the exact package versions pinned in uv.lock
COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/uv

WORKDIR /app

# Use the image's own Python rather than downloading one
ENV UV_PYTHON_DOWNLOADS=never \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

# Dependencies are installed before the code is copied, so a code change
# rebuilds in seconds instead of reinstalling every package
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --locked --no-dev --no-install-project

COPY . .

ENV PATH="/app/.venv/bin:$PATH"

EXPOSE 8000
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
