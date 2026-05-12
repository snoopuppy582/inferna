# Inferna

<p align="center">
  <img src="https://img.shields.io/badge/status-mvp/alpha-yellow" alt="Status: MVP/Alpha">
  <img src="https://img.shields.io/github/actions/workflow/status/inferna/inferna/ci.yml?branch=main&label=CI&logo=github" alt="CI">
  <img src="https://img.shields.io/github/v/release/inferna/inferna?logo=github" alt="Release">
  <img src="https://img.shields.io/github/stars/inferna/inferna?style=flat&logo=github" alt="Stars">
  <img src="https://img.shields.io/badge/python-3.10%2B-blue?logo=python" alt="Python">
  <img src="https://img.shields.io/github/license/inferna/inferna?logo=opensourceinitiative" alt="License">
  <img src="https://img.shields.io/badge/PRs-welcome-brightgreen" alt="PRs Welcome">
</p>

**Inferna** is a distributed GPU cluster orchestration platform. It unites GPU servers across geographic locations into a single compute cluster for LLM inference with an OpenAI-compatible API.

> ⚠️ **Status: MVP / Alpha** — This project is in active early development. APIs may change, features are limited, and security is not fully hardened. Not recommended for production use.

## Problem Statement

Running LLM inference across multiple GPU servers is complex. vLLM works on one node. Ray Serve is hard to configure. Inferna solves this with a single command.

## Features

- **Unified API**: OpenAI-compatible `/v1/chat/completions` with streaming support
- **Distributed Workers**: Add any GPU server with one command
- **Real-time Dashboard**: Web UI with live metrics via Server-Sent Events (SSE)
- **vLLM Engine**: Industry-standard LLM inference engine with subprocess isolation
- **Docker Compose**: One-command deployment with GPU passthrough support
- **gRPC Control Plane**: Efficient bidirectional communication for heartbeats and commands
- **Model Management**: Register models, deploy to specific nodes, monitor status
- **JWT Authentication**: Secure API access with token-based auth
- **PostgreSQL Support**: Production-ready database backend (SQLite for development)
- **Auto-Scheduler**: Intelligent node selection based on GPU memory and load
- **CI/CD Pipeline**: Automated testing and Docker builds on every commit

## Quick Start

### Prerequisites

- Docker & Docker Compose
- NVIDIA GPU + drivers (for worker with GPU passthrough)

### 1. Start Services

```bash
docker compose up -d
```

### 2. Access Dashboard

Open http://localhost:8080 in your browser

### 3. Deploy a Model

```bash
# Register a model
curl -X POST http://localhost:8000/api/v1/models \
  -H "Content-Type: application/json" \
  -d '{
    "name": "Qwen2.5-7B",
    "hf_repo_id": "Qwen/Qwen2.5-7B-Instruct",
    "format": "safetensors",
    "param_count": 7000000000,
    "required_vram_gb": 16
  }'

# Deploy to a worker node
curl -X POST http://localhost:8000/api/v1/deployments \
  -H "Content-Type: application/json" \
  -d '{
    "model_id": "<model-id>",
    "node_id": "<node-id>",
    "engine_config": {
      "tensor_parallel_size": 1
    }
  }'
```

### 4. Run Inference

```bash
curl http://localhost:8000/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "<deployment-id>",
    "messages": [{"role": "user", "content": "Hello!"}],
    "stream": true
  }'
```

### 2. Start Services

```bash
docker compose up -d
```

### 3. Access Dashboard

Open http://localhost:8080 in your browser

### 4. Deploy a Model

```bash
# Register a model
curl -X POST http://localhost:8000/api/v1/models \
  -H "Content-Type: application/json" \
  -d '{
    "name": "Qwen2.5-7B",
    "hf_repo_id": "Qwen/Qwen2.5-7B-Instruct",
    "format": "safetensors",
    "param_count": 7000000000,
    "required_vram_gb": 16
  }'

# Deploy to a worker node
curl -X POST http://localhost:8000/api/v1/deployments \
  -H "Content-Type: application/json" \
  -d '{
    "model_id": "<model-id-from-previous-step>",
    "node_id": "<node-id-from-dashboard>",
    "engine_config": {
      "tensor_parallel_size": 1
    }
  }'
```

### 5. Run Inference

```bash
curl http://localhost:8000/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "<deployment-id>",
    "messages": [{"role": "user", "content": "Hello!"}],
    "stream": true
  }'
```

## Architecture

Inferna follows a control plane / worker agent architecture:

```
┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│   Browser   │     │  Worker 1   │     │  Worker 2   │
│  (React UI) │     │ (vLLM+GPU)  │     │ (vLLM+GPU)  │
└──────┬──────┘     └──────┬──────┘     └──────┬──────┘
       │ HTTP/SSE          │ gRPC              │ gRPC
       ▼                   ▼                   ▼
┌─────────────────────────────────────────────────────┐
│                 Inferna Server                      │
│    FastAPI + gRPC + SQLAlchemy + SQLite/PostgreSQL  │
└─────────────────────────────────────────────────────┘
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for detailed system design.

## Use Cases

- **Home Cluster**: Connect multiple gaming PCs into a private LLM inference cluster
- **Edge Inference**: Deploy models close to data sources across geographic locations
- **Team Collaboration**: Share GPU resources across team members with JWT auth
- **Development & Testing**: Single-command GPU simulation for CI/CD pipelines

## API Reference

The server exposes two API families:

| API | Base Path | Purpose |
|-----|-----------|---------|
| Management | `/api/v1/*` | Cluster management (nodes, models, deployments) |
| Inference | `/v1/*` | OpenAI-compatible inference |

See [docs/API.md](docs/API.md) for complete API documentation with examples.

## Configuration

### Environment Variables

Copy `.env.example` to `.env` and customize:

```bash
# Server
INFERNA_HOST=0.0.0.0
INFERNA_PORT=8000
INFERNA_GRPC_PORT=50051
INFERNA_DB_PATH=data/inferna.db
INFERNA_CORS_ORIGIN=http://localhost:5173
INFERNA_LOG_LEVEL=info

# Worker
INFERNA_SERVER_HOST=localhost
INFERNA_SERVER_GRPC_PORT=50051
INFERNA_HEARTBEAT_INTERVAL=5
INFERNA_NODE_NAME=auto
INFERNA_WORKER_LOG_LEVEL=info
```

### YAML Configuration

Alternatively, use YAML files in `config/`:

- `config/server.yaml` — Server configuration
- `config/worker.yaml` — Worker configuration

## Comparison

| Feature | Inferna | vLLM | Ray Serve | TGI | LocalAI |
|---------|---------|------|-----------|-----|---------|
| Multi-node orchestration | ✅ | ❌ | ✅ | ❌ | ❌ |
| OpenAI-compatible API | ✅ | ✅ | ❌ | ✅ | ✅ |
| Web Dashboard | ✅ | ❌ | ❌ | ❌ | ✅ |
| Auto node placement | ✅ | N/A | ✅ | N/A | N/A |
| JWT Authentication | ✅ | ❌ | ❌ | ❌ | ❌ |
| PostgreSQL support | ✅ | ❌ | ✅ | ❌ | ❌ |
| Docker Compose (1 cmd) | ✅ | ❌ | ❌ | ✅ | ✅ |
| GPU Metrics & Monitoring | ✅ | ❌ | ❌ | ❌ | ❌ |
| One-command setup | ✅ | N/A | ❌ | ✅ | ✅ |

## Project Structure

```
inferna/
├── server/                 # Control plane (FastAPI + gRPC)
│   ├── inferna_server/
│   │   ├── api/           # REST API endpoints
│   │   ├── grpc_server/   # gRPC server
│   │   ├── models/        # SQLAlchemy models
│   │   ├── services/      # Business logic
│   │   └── proto/         # Compiled protobuf files
│   └── tests/
├── worker/                 # Worker agent
│   ├── inferna_worker/
│   │   ├── engine/        # vLLM subprocess manager
│   │   └── grpc_client/   # gRPC client
│   └── tests/
├── frontend/               # React dashboard
│   ├── src/
│   └── dist/
├── proto/                  # Protocol buffer definitions
├── config/                 # YAML configurations
├── docker-compose.yml
└── scripts/
```

## Roadmap

See [ROADMAP.md](./ROADMAP.md) for our full development plan including SGLang support, Redis integration, k8s operator, and more.

## Documentation

- [Architecture](docs/ARCHITECTURE.md) — System design and data flows
- [API Reference](docs/API.md) — Complete API documentation
- [Deployment Guide](docs/DEPLOYMENT.md) — Production deployment with Docker
- [Development Guide](docs/DEVELOPMENT.md) — Local setup and contributing

## Development

```bash
# Install server dependencies
cd server && pip install -e ".[dev]"

# Install worker dependencies
cd worker && pip install -e ".[dev]"

# Install frontend dependencies
cd frontend && npm install

# Run tests
pytest server/tests worker/tests

# Lint
ruff check server/ worker/
```

See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) for detailed setup instructions.

## Community

- 💬 [GitHub Discussions](https://github.com/inferna/inferna/discussions) — Ask questions and share ideas
- 💎 [Discord](https://discord.gg/inferna) — Real-time chat with the community
- 📱 [Telegram](https://t.me/inferna) — Quick updates and group chat
- 🐦 [Twitter/X](https://twitter.com/inferna) — Announcements

See [COMMUNITY.md](./COMMUNITY.md) for all community channels and resources.

## 🤝 Contributors Welcome

We welcome contributions of all sizes! Here's how to get started:
- Check our [Contributing Guide](./CONTRIBUTING.md)
- Browse [good first issues](https://github.com/inferna/inferna/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22)
- Join our [Discord](https://discord.gg/inferna) or [Telegram](https://t.me/inferna)
- Read our [Code of Conduct](./CODE_OF_CONDUCT.md)

## License

MIT
