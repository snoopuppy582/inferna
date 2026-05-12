# Inferna

<p align="center">
  <img src="https://img.shields.io/badge/status-mvp/alpha-yellow" alt="Status: MVP/Alpha">
  <img src="https://img.shields.io/badge/python-3.10%2B-blue" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/license-MIT-green" alt="MIT License">
  <img src="https://img.shields.io/badge/PRs-welcome-brightgreen" alt="PRs Welcome">
</p>

**Inferna** is a distributed GPU cluster orchestration platform. It unites GPU servers across geographic locations into a single compute cluster for LLM inference with an OpenAI-compatible API.

> ⚠️ **Status: MVP / Alpha** — This project is in active early development. APIs may change, features are limited, and security is not fully hardened. Not recommended for production use.

## Features

- **Unified API**: OpenAI-compatible `/v1/chat/completions` with streaming support
- **Distributed Workers**: Add any GPU server with one command
- **Real-time Dashboard**: Web UI with live metrics via Server-Sent Events (SSE)
- **vLLM Engine**: Industry-standard LLM inference engine with subprocess isolation
- **Docker Compose**: One-command deployment with GPU passthrough support
- **gRPC Control Plane**: Efficient bidirectional communication for heartbeats and commands
- **Model Management**: Register models, deploy to specific nodes, monitor status

## Quick Start

### Prerequisites

- Docker & Docker Compose
- NVIDIA GPU + drivers (for worker with GPU passthrough)
- Python 3.11+ (for local development)
- Node.js 18+ (for frontend development)

### 1. Clone and Configure

```bash
git clone <repository-url> && cd inferna
cp .env.example .env
# Edit .env if needed (default token works for development)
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
┌─────────────────┐      gRPC       ┌─────────────────┐
│   Control Plane │ ◄─────────────► │  Worker Agent   │
│     (Server)    │                 │   (GPU Node)    │
│                 │                 │                 │
│ - FastAPI REST  │                 │ - vLLM Engine   │
│ - gRPC Server   │                 │ - GPU Monitor   │
│ - SQLite DB     │                 │ - Heartbeat     │
│ - Event Bus     │                 │                 │
└────────┬────────┘                 └─────────────────┘
         │
         │ SSE
         ▼
┌─────────────────┐
│   Web UI        │
│  (Dashboard)    │
└─────────────────┘
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for detailed system design.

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

## License

MIT
