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

# Put the project under /app/<service_name> so it remains an importable package directory
WORKDIR /app/anonymizer

# Leverage Docker layer caching for deps
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev || uv sync --no-dev
RUN uv run python -m ensurepip --upgrade

# Copy the rest of the source (detectors/, utils/, main.py, client_mcp.py, etc.)
COPY . .

# Optional: spaCy models (uncomment if you truly need them baked into the image)
# RUN uv run python -m spacy download ca_core_news_trf
# RUN uv run python -m spacy download es_core_news_md

# Ensure Python can import the package from /app by having /app on sys.path
ENV PYTHONPATH=/app/anonymizer

EXPOSE 8009

# Run as a module so relative imports work (adjust module path to your actual package)
CMD ["uv", "run", "python", "-m", "anonymizer.main"]
