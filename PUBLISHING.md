# Publishing Guide

This document describes how to build and publish Inferna Docker images.

## Prerequisites

- Docker with Buildx support
- Write access to GitHub Container Registry (ghcr.io)

## Automated Publishing

Images are automatically built and published via GitHub Actions when a
semver tag is pushed:

```bash
git tag v0.1.0
git push origin v0.1.0
```

The [publish workflow](.github/workflows/publish.yml) will:

1. Build images for `linux/amd64` and `linux/arm64`
2. Push to `ghcr.io/inferna/inferna-{server,worker,frontend}`
3. Tag with semver (`v0.1.0`, `v0.1`, `v0`) and commit SHA

## Manual Publishing

```bash
# Build and tag
docker build -f Dockerfile.server -t ghcr.io/inferna/inferna-server:latest .
docker build -f Dockerfile.worker -t ghcr.io/inferna/inferna-worker:latest .
docker build -f Dockerfile.frontend -t ghcr.io/inferna/inferna-frontend:latest .

# Push
docker push ghcr.io/inferna/inferna-server:latest
docker push ghcr.io/inferna/inferna-worker:latest
docker push ghcr.io/inferna/inferna-frontend:latest
```

## Using Pre-built Images

```bash
# Pull and run with pre-built images
INFERNA_PULL_POLICY=always docker compose up -d

# Or use a specific version
INFERNA_VERSION=v0.1.0 INFERNA_PULL_POLICY=always docker compose up -d
```

## Images

| Image | Path | Base |
|-------|------|------|
| Server | `ghcr.io/inferna/inferna-server` | python:3.11-slim |
| Worker | `ghcr.io/inferna/inferna-worker` | python:3.11-slim |
| Frontend | `ghcr.io/inferna/inferna-frontend` | nginx:alpine |
