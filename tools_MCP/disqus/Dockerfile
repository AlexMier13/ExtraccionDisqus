FROM python:3.13-slim

ENV DEBIAN_FRONTEND=noninteractive \
    PIP_DISABLE_PIP_VERSION_CHECK=on \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl ca-certificates bash build-essential git \
 && rm -rf /var/lib/apt/lists/*

RUN curl -LsSf https://astral.sh/uv/install.sh | sh
ENV PATH="/root/.local/bin:${PATH}"

# Put the project under /app/disqus so "disqus" remains an importable package directory
WORKDIR /app/disqus

# Leverage Docker layer caching for deps
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev || uv sync --no-dev
RUN uv run python -m ensurepip --upgrade

# Copy the rest of the source (includes __init__.py, main.py, API_disqus/, etc.)
COPY . .

# Ensure Python can import the "disqus" package from /app/disqus by having /app on sys.path
ENV PYTHONPATH=/app

EXPOSE 8007

# Run as a module so relative imports work
CMD ["uv", "run", "python", "-m", "disqus.main"]
