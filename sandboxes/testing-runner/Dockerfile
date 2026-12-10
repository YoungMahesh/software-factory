# Prepared Testing Worker image (ADR 0183): the reused live Issues suite, its browser and recording tools,
# the Python backend it starts, the dashboard it starts, and the Docker client that launches the
# automation runtime. Build from the repository root; nothing in the image is a secret.
ARG NODE_MAJOR=24
ARG PYTHON_VERSION=3.12
ARG PNPM_VERSION=10.31.0
FROM node:${NODE_MAJOR}-bookworm-slim AS node
FROM docker:27-cli AS docker-cli

FROM python:${PYTHON_VERSION}-slim-bookworm AS base
ARG PNPM_VERSION
ARG FACTORY_REVISION=unknown
ENV FACTORY_REVISION=${FACTORY_REVISION} \
    FACTORY_TESTING_REPO_ROOT=/opt/factory \
    CHROME_PATH=/usr/bin/chromium \
    FFMPEG_PATH=/usr/bin/ffmpeg \
    PYTHONUNBUFFERED=1

COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -sf ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -sf ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx
COPY --from=docker-cli /usr/local/bin/docker /usr/local/bin/docker

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates curl git chromium ffmpeg fonts-liberation \
    && rm -rf /var/lib/apt/lists/*
RUN npm install --global pnpm@${PNPM_VERSION}
RUN curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR=/usr/local/bin UV_NO_MODIFY_PATH=1 sh \
    && uv --version

WORKDIR /opt/factory

# Python: the backend that the suite starts, installed from the same pyproject the Factory Backend uses.
# The layout matches the checkout: the manifest loader resolves scripts/ beside sandboxes/.
COPY pyproject.toml ./
COPY sandboxes ./sandboxes
COPY scripts ./scripts
RUN uv venv --python ${PYTHON_VERSION} .venv \
    && uv pip install --python .venv/bin/python -e . \
    && .venv/bin/python -c "import sandbox.server"

# Dashboard: the Next.js app that the suite starts, installed from the frozen lockfile.
COPY dashboard/package.json dashboard/pnpm-lock.yaml dashboard/pnpm-workspace.yaml dashboard/tsconfig.json ./dashboard/
COPY dashboard/packages ./dashboard/packages
COPY dashboard/apps/web ./dashboard/apps/web
RUN pnpm --dir dashboard install --frozen-lockfile --filter @dashboard/web... \
    && test -e dashboard/apps/web/node_modules/next

RUN useradd --create-home --uid 10010 testing-worker \
    && mkdir -p /var/lib/factory-testing /srv/testing-reports \
    && chown testing-worker:testing-worker /var/lib/factory-testing /srv/testing-reports

ENTRYPOINT ["node", "/opt/factory/dashboard/apps/web/scripts/test-run-worker/index.mjs"]
