# Changelog

All notable changes to Inferna are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Planned
- PostgreSQL support for horizontal scaling
- Redis-backed event bus for distributed deployments
- JWT authentication for API access
- mTLS for gRPC worker communication
- P2P model shard distribution across workers
- Pipeline parallelism for large models
- Kubernetes deployment manifests

---

## [0.1.0-mvp] - 2026-05-11

### Added

#### Core Infrastructure
- Initial MVP release
- Control Plane server with FastAPI + gRPC
- Worker agent with GPU monitoring (pynvml)
- vLLM engine subprocess manager with health checks
- OpenAI-compatible API proxy with streaming support
- Real-time SSE dashboard with live metrics
- Web UI with React + Vite + TailwindCSS
- Docker Compose deployment with GPU passthrough

#### API Endpoints
- `GET /health` — Health check endpoint
- `GET /api/v1/nodes` — List registered GPU nodes
- `GET /api/v1/nodes/{id}` — Get node details
- `GET /api/v1/nodes/{id}/metrics` — Get node metrics history
- `GET /api/v1/models` — List registered models
- `POST /api/v1/models` — Register new model
- `GET /api/v1/deployments` — List deployments
- `POST /api/v1/deployments` — Create deployment
- `DELETE /api/v1/deployments/{id}` — Undeploy model
- `GET /api/v1/events` — Server-Sent Events for real-time updates
- `GET /v1/models` — OpenAI-compatible model list
- `POST /v1/chat/completions` — Chat completion with streaming
- `POST /v1/completions` — Text completion

#### gRPC Services
- `Register` — Worker registration with token authentication
- `Heartbeat` — Bidirectional heartbeat with command piggybacking
- `StreamLogs` — vLLM log streaming from worker to server

#### Database
- SQLite database with SQLAlchemy async
- Node registration and status tracking
- GPU device tracking per node
- Model metadata storage
- Deployment state management
- Metric snapshots time-series

#### Worker Features
- Automatic node registration
- Periodic GPU metric collection (util%, VRAM, temp)
- Heartbeat loop with exponential backoff
- vLLM engine lifecycle management
- Command execution from server (deploy, undeploy)

#### Frontend Dashboard
- Node list with status indicators
- Real-time metrics via SSE
- GPU utilization charts (Recharts)
- Deployment management UI
- Chat playground for testing models
- Responsive design (mobile-friendly)

#### Testing
- Comprehensive test suite (150+ tests)
- Server API tests (health, nodes, models, deployments)
- gRPC server tests
- SSE streaming tests
- OpenAI proxy tests
- Worker heartbeat tests
- Health service tests
- Integration tests

#### Developer Experience
- Ruff linting and formatting
- Pyright type checking
- pytest test runner with coverage
- Docker Compose for local development
- Mock worker for testing without GPU
- Structured logging with structlog

### Technical Details

#### Dependencies
- **Server**: FastAPI, SQLAlchemy (aiosqlite), grpcio, structlog, httpx
- **Worker**: grpcio, pynvml, asyncio, subprocess
- **Frontend**: React 18, Vite, TailwindCSS, Recharts, react-router-dom
- **Testing**: pytest, pytest-asyncio, pytest-cov, httpx

#### Protocols
- **gRPC**: Control plane communication (server ↔ worker)
- **REST**: Management API (client ↔ server)
- **SSE**: Real-time updates (server → dashboard)
- **HTTP**: vLLM engine communication

#### Security
- Pre-shared registration token for workers
- In-memory rate limiting (60 req/min)
- CORS configuration for frontend

### Known Limitations

- Single control plane instance (no HA)
- SQLite database (single writer)
- In-memory event bus (no persistence)
- No authentication for REST API
- No TLS encryption
- vLLM engine only (no SGLang/llama.cpp)
- Direct HuggingFace downloads (no P2P)

---

## Version History

| Version | Date | Description |
|---------|------|-------------|
| 0.1.0-mvp | 2026-05-11 | Initial MVP release |
