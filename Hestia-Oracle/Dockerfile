# Build from the repo root (docker-compose.global.yml: context ".") so the shared hestia_common package and the
# WebUI SDK are available.

# ── UI bundle (plugin contract): Hestia-Oracle/ui → /ui/dist/webui/oracle.js (page Cervello, widget) ──
FROM node:22-alpine AS ui-build
WORKDIR /sdk
COPY Hestia-Shared/webui-sdk/package.json Hestia-Shared/webui-sdk/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY Hestia-Shared/webui-sdk/src ./src
COPY Hestia-Shared/webui-sdk/build.mjs ./
COPY Hestia-Oracle/ui/ /ui/
RUN node build.mjs plugin /ui/src/index.ts /ui/dist/webui/oracle.js

# Use a lightweight Python image
FROM python:3.12-slim

# Set the working directory inside the container
WORKDIR /code

# No compiler and no npm cache: every library has a ready wheel, and the two were 200 MB of download on a slow line.
# Optional Claude Code CLI for the "code" use case (Forge engine `claude`,
# Claude Pro/Max subscription). Default on; ORACLE_INSTALL_CLAUDE_CODE=0 in the root .env to skip.
# Optional Codex CLI for the external brain mode (oracle.brain.agent = codex, ChatGPT login): off by default,
# ORACLE_INSTALL_CODEX=1 in the root .env to bake it in.
ARG INSTALL_CLAUDE_CODE=1
ARG INSTALL_CODEX=0
# The release passes the newest version, so a cached layer never ships an old program (its models would be old too).
ARG CLAUDE_CODE_VERSION=latest
RUN apt-get update && apt-get install -y --no-install-recommends git curl ca-certificates gnupg \
    && if [ "$INSTALL_CLAUDE_CODE" = "1" ] || [ "$INSTALL_CODEX" = "1" ]; then \
         curl -fsSL https://deb.nodesource.com/setup_22.x | bash - \
         && apt-get install -y --no-install-recommends nodejs; \
       fi \
    && if [ "$INSTALL_CLAUDE_CODE" = "1" ]; then npm install -g @anthropic-ai/claude-code@"$CLAUDE_CODE_VERSION"; fi \
    && if [ "$INSTALL_CODEX" = "1" ]; then npm install -g @openai/codex; fi \
    && rm -rf /var/lib/apt/lists/* /root/.npm

# Copy requirements first (cached independently of code changes)
COPY Hestia-Oracle/requirements.txt /code/requirements.txt

# Install dependencies (cached independently of code changes)
RUN pip install --no-cache-dir --upgrade -r /code/requirements.txt

# Claude Code (Forge engine `claude`) runs every service's pytest suite from here:
# install the union of the services' light deps, and trust the repo mounted from
# the host (otherwise git refuses it: "dubious ownership").
COPY Hestia-Hephaestus/requirements-forge-tests.txt /code/requirements-forge-tests.txt
RUN if [ "$INSTALL_CLAUDE_CODE" = "1" ]; then \
      pip install --no-cache-dir -r /code/requirements-forge-tests.txt; fi \
    && git config --system --add safe.directory '*'

# Copy all application code last (this layer changes frequently)
COPY Hestia-Shared/hestia_common /code/hestia_common
COPY Hestia-Oracle/app/ /code/
# Outside /code: the compose dev mount ./Hestia-Oracle/app:/code must not hide the bundle.
COPY --from=ui-build /ui/dist /ui/dist
ENV ORACLE_UI_DIST=/ui/dist

# Expose the API port
EXPOSE 19004

# Start the FastAPI server
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "19004"]