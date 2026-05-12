# Development Guide

Contributing guide and local development setup for Inferna.

## Prerequisites

- Python 3.11+
- Node.js 18+
- npm or pnpm
- Git
- Docker (optional, for testing deployment)

## Project Structure

```
inferna/
├── server/                 # Control plane (FastAPI + gRPC)
│   ├── pyproject.toml      # Python package config
│   ├── inferna_server/     # Source code
│   │   ├── api/           # REST API endpoints
│   │   ├── grpc_server/   # gRPC server
│   │   ├── models/        # SQLAlchemy models
│   │   ├── services/      # Business logic
│   │   ├── scheduler/     # Placement scheduler
│   │   ├── proto/         # Compiled protobuf files
│   │   ├── config.py      # Configuration loader
│   │   ├── database.py    # Database setup
│   │   └── main.py        # Application entry point
│   └── tests/             # Test suite
├── worker/                 # Worker agent
│   ├── pyproject.toml      # Python package config
│   ├── inferna_worker/     # Source code
│   │   ├── engine/        # vLLM subprocess manager
│   │   ├── grpc_client/   # gRPC client
│   │   ├── monitor/       # GPU monitoring (NVML)
│   │   ├── heartbeat/     # Heartbeat loop
│   │   ├── config.py      # Configuration loader
│   │   └── main.py        # Application entry point
│   └── tests/             # Test suite
├── frontend/               # React dashboard
│   ├── package.json        # Node dependencies
│   ├── vite.config.ts      # Vite configuration
│   ├── tailwind.config.js  # TailwindCSS config
│   ├── tsconfig.json       # TypeScript config
│   ├── index.html          # HTML entry point
│   └── src/               # React source code
├── proto/                  # Protocol buffer definitions
│   └── cluster.proto       # gRPC service definitions
├── config/                 # YAML configurations
│   ├── server.yaml         # Server config
│   └── worker.yaml         # Worker config
├── scripts/                # Utility scripts
├── docker-compose.yml      # Docker Compose config
├── Dockerfile.server       # Server Docker image
├── Dockerfile.worker       # Worker Docker image
├── Dockerfile.frontend     # Frontend Docker image
└── .env.example            # Environment variables template
```

## Local Setup

### 1. Clone repository

```bash
git clone <repository-url> && cd inferna
```

### 2. Set up server

```bash
cd server

# Create virtual environment
python -m venv .venv
source .venv/bin/activate  # Linux/macOS
# or: .venv\Scripts\activate  # Windows

# Install with dev dependencies
pip install -e ".[dev]"
```

### 3. Set up worker

```bash
cd worker

# Create virtual environment
python -m venv .venv
source .venv/bin/activate  # Linux/macOS
# or: .venv\Scripts\activate  # Windows

# Install with dev dependencies
pip install -e ".[dev]"
```

### 4. Set up frontend

```bash
cd frontend

# Install dependencies
npm install
```

### 5. Configure environment

```bash
# Copy example config
cp .env.example .env

# Edit .env with your settings
# Default values work for local development
```

## Running Services

### Server

```bash
cd server
source .venv/bin/activate
python -m inferna_server
```

Server starts on:
- REST API: http://localhost:8000
- gRPC: localhost:50051

### Worker

```bash
cd worker
source .venv/bin/activate
python -m inferna_worker
```

The worker connects to the server and registers automatically.

### Frontend

```bash
cd frontend
npm run dev
```

Frontend starts on: http://localhost:5173

### Mock Worker (for testing without GPU)

```bash
bash scripts/mock-worker.sh
```

## Testing

### Run all tests

```bash
# Server tests
pytest server/tests -v

# Worker tests
pytest worker/tests -v

# All tests
pytest server/tests worker/tests -v
```

### Run specific tests

```bash
# By file
pytest server/tests/test_api_health.py -v

# By function
pytest server/tests/test_nodes.py::test_list_nodes -v

# By keyword
pytest -k "health" -v
```

### Test coverage

```bash
pytest server/tests worker/tests --cov=inferna_server --cov=inferna_worker --cov-report=html
```

Open `htmlcov/index.html` in browser to view coverage report.

## Code Style

### Linting

```bash
# Server
ruff check server/

# Worker
ruff check worker/

# Fix auto-fixable issues
ruff check server/ worker/ --fix
```

### Type checking

```bash
# Server
pyright server/

# Worker
pyright worker/
```

### Formatting

Code is formatted with ruff:

```bash
ruff format server/ worker/
```

## Protobuf Compilation

If you modify `proto/cluster.proto`, regenerate Python files:

```bash
# Install protobuf compiler
pip install grpcio-tools

# Generate files
python -m grpc_tools.protoc \
  -Iproto \
  --python_out=server/inferna_server/proto \
  --grpc_python_out=server/inferna_server/proto \
  proto/cluster.proto
```

## Frontend Development

### Development server

```bash
cd frontend
npm run dev
```

### Build for production

```bash
cd frontend
npm run build
```

Build output is in `frontend/dist/`.

### Preview production build

```bash
cd frontend
npm run preview
```

### Linting

```bash
cd frontend
npm run lint
```

## Adding New Models

### 1. Register model metadata

```bash
curl -X POST http://localhost:8000/api/v1/models \
  -H "Content-Type: application/json" \
  -d '{
    "name": "MyModel-7B",
    "hf_repo_id": "org/MyModel-7B-Instruct",
    "format": "safetensors",
    "param_count": 7000000000,
    "required_vram_gb": 16.0
  }'
```

### 2. Deploy to a node

```bash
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

### 3. Test inference

```bash
curl http://localhost:8000/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "<deployment-id>",
    "messages": [{"role": "user", "content": "Hello!"}]
  }'
```

## Debugging

### Server logs

```bash
# Set debug log level
export INFERNA_LOG_LEVEL=debug
python -m inferna_server
```

### Worker logs

```bash
# Set debug log level
export INFERNA_LOG_LEVEL=debug
python -m inferna_worker
```

### Database inspection

```bash
# Install SQLite browser
sqlite3 data/inferna.db

# List tables
.tables

# Query nodes
SELECT * FROM node;

# Query deployments
SELECT * FROM deployment;
```

### API debugging

```bash
# Install httpie for better CLI experience
pip install httpie

# Test endpoints
http GET http://localhost:8000/api/v1/nodes
http GET http://localhost:8000/api/v1/models
```

## Common Issues

### Import errors

Ensure you're in the correct virtual environment:

```bash
source server/.venv/bin/activate  # For server
source worker/.venv/bin/activate  # For worker
```

### Port conflicts

If ports are in use, change in `.env`:

```bash
INFERNA_PORT=8001  # Instead of 8000
```

### Frontend CORS errors

Ensure server CORS origin matches frontend URL:

```bash
INFERNA_CORS_ORIGIN=http://localhost:5173
```

### GPU not detected (worker)

Ensure NVIDIA drivers and pynvml are installed:

```bash
pip install pynvml
nvidia-smi  # Verify GPU access
```

## Contributing

### Pull Request Process

1. Fork the repository
2. Create a feature branch: `git checkout -b feature/my-feature`
3. Make changes and write tests
4. Run tests: `pytest server/tests worker/tests -v`
5. Run linter: `ruff check server/ worker/`
6. Commit changes: `git commit -m "Add my feature"`
7. Push to branch: `git push origin feature/my-feature`
8. Open a Pull Request

### Commit Messages

Follow conventional commits:

```
feat: add model versioning support
fix: resolve heartbeat timeout issue
docs: update API reference
test: add integration tests for deployment
chore: update dependencies
```

### Code Review Guidelines

- Write clear, descriptive commit messages
- Add tests for new functionality
- Update documentation for API changes
- Keep PRs focused and small
- Respond to feedback promptly

## Release Process

### Version bumping

Update version in:
- `server/pyproject.toml`
- `worker/pyproject.toml`
- `frontend/package.json`

### Changelog

Update `CHANGELOG.md` with changes in this release.

### Build and test

```bash
# Run all tests
pytest server/tests worker/tests -v

# Build frontend
cd frontend && npm run build

# Build Docker images
docker compose build
```

### Tag release

```bash
git tag -a v0.1.0 -m "Release v0.1.0"
git push origin v0.1.0
```
