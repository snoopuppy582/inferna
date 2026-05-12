# Deployment Guide

Production deployment guide for Inferna using Docker Compose.

## Prerequisites

- Docker 20.10+
- Docker Compose 2.0+
- NVIDIA GPU drivers (for GPU workers)
- NVIDIA Container Toolkit (for GPU passthrough)

## Quick Start

### 1. Clone and Configure

```bash
git clone <repository-url> && cd inferna
cp .env.example .env
```

### 2. Configure environment

Edit `.env` file:

```bash
# Server
INFERNA_HOST=0.0.0.0
INFERNA_PORT=8000
INFERNA_GRPC_PORT=50051
INFERNA_DB_PATH=data/inferna.db
INFERNA_CORS_ORIGIN=http://localhost:8080
INFERNA_LOG_LEVEL=INFO

# Worker
INFERNA_SERVER_HOST=server
INFERNA_SERVER_GRPC_PORT=50051
INFERNA_REGISTRATION_TOKEN=inferna-dev-token
INFERNA_NODE_NAME=worker-1
INFERNA_LOG_LEVEL=INFO
```

### 3. Start services

```bash
docker compose up -d
```

### 4. Verify deployment

```bash
# Check container status
docker compose ps

# View logs
docker compose logs -f server
docker compose logs -f worker
docker compose logs -f frontend

# Test health endpoint
curl http://localhost:8000/health
```

### 5. Access dashboard

Open http://localhost:8080 in your browser.

## GPU Passthrough

To enable GPU access for the worker, uncomment the GPU configuration in `docker-compose.yml`:

```yaml
services:
  worker:
    # ... other config ...
    deploy:
      resources:
        reservations:
          devices:
            - driver: nvidia
              count: all
              capabilities: [gpu]
```

### NVIDIA Container Toolkit

Install the NVIDIA Container Toolkit on the host:

**Ubuntu/Debian**
```bash
# Add repository
curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey | sudo gpg --dearmor -o /usr/share/keyrings/nvidia-container-toolkit.gpg
curl -s -L https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list | sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit.gpg] https://#g' | sudo tee /etc/apt/sources.list.d/nvidia-container-toolkit.list

# Install
sudo apt-get update
sudo apt-get install -y nvidia-container-toolkit

# Configure Docker
sudo nvidia-ctk runtime configure --runtime=docker
sudo systemctl restart docker
```

**Verify GPU access**
```bash
docker run --rm --gpus all nvidia/cuda:12.0-base nvidia-smi
```

## Environment Variables Reference

### Server

| Variable | Default | Description |
|----------|---------|-------------|
| `INFERNA_HOST` | `0.0.0.0` | Server bind address |
| `INFERNA_PORT` | `8000` | REST API port |
| `INFERNA_GRPC_PORT` | `50051` | gRPC server port |
| `INFERNA_DB_PATH` | `data/inferna.db` | SQLite database path |
| `INFERNA_CORS_ORIGIN` | `http://localhost:8080` | CORS allowed origin |
| `INFERNA_LOG_LEVEL` | `INFO` | Log level (DEBUG, INFO, WARNING, ERROR) |
| `INFERNA_REGISTRATION_TOKEN` | (required) | Worker registration token |

### Worker

| Variable | Default | Description |
|----------|---------|-------------|
| `INFERNA_SERVER_HOST` | `localhost` | Server hostname |
| `INFERNA_SERVER_GRPC_PORT` | `50051` | Server gRPC port |
| `INFERNA_REGISTRATION_TOKEN` | (required) | Registration token |
| `INFERNA_NODE_NAME` | `auto` | Node name (auto = hostname) |
| `INFERNA_HEARTBEAT_INTERVAL` | `5` | Heartbeat interval in seconds |
| `INFERNA_LOG_LEVEL` | `INFO` | Log level |

### Frontend

| Variable | Default | Description |
|----------|---------|-------------|
| `VITE_API_URL` | (auto) | Backend API URL (configured via nginx) |

## Adding Worker Nodes

### Option 1: Docker Compose (same host)

Add additional worker services to `docker-compose.yml`:

```yaml
services:
  worker-1:
    <<: *worker-config
    environment:
      - INFERNA_NODE_NAME=worker-1

  worker-2:
    <<: *worker-config
    environment:
      - INFERNA_NODE_NAME=worker-2
```

### Option 2: Remote Workers

Deploy workers on remote hosts:

1. Build worker image:
```bash
docker build -f Dockerfile.worker -t inferna-worker .
```

2. Run on remote host:
```bash
docker run -d \
  --name inferna-worker \
  --gpus all \
  -e INFERNA_SERVER_HOST=<server-ip> \
  -e INFERNA_SERVER_GRPC_PORT=50051 \
  -e INFERNA_REGISTRATION_TOKEN=inferna-dev-token \
  -e INFERNA_NODE_NAME=remote-worker-1 \
  inferna-worker
```

## Monitoring and Logs

### Container Logs

```bash
# All services
docker compose logs -f

# Specific service
docker compose logs -f server
docker compose logs -f worker
docker compose logs -f frontend
```

### Application Logs

Logs are structured JSON format:

```json
{"level": "info", "event": "worker_registered", "node_id": "node-abc123", "timestamp": "2026-05-11T10:00:00Z"}
{"level": "info", "event": "heartbeat_received", "node_id": "node-abc123", "timestamp": "2026-05-11T10:00:05Z"}
```

### Metrics

Access real-time metrics via:

1. **Dashboard**: http://localhost:8080
2. **API**: `GET /api/v1/nodes/{node_id}/metrics`
3. **SSE**: `GET /api/v1/events`

### Health Checks

```bash
# Server health
curl http://localhost:8000/health

# Check container health
docker compose ps
```

## Data Persistence

### Database

The SQLite database is persisted to `./data/inferna.db`:

```yaml
volumes:
  - ./data:/app/data
```

### Model Cache

Workers download models directly from HuggingFace. Cache location depends on the worker host configuration.

## Backup and Restore

### Backup Database

```bash
# Stop services
docker compose down

# Backup database
cp data/inferna.db data/inferna.db.backup.$(date +%Y%m%d)

# Restart services
docker compose up -d
```

### Restore Database

```bash
# Stop services
docker compose down

# Restore database
cp data/inferna.db.backup.20260511 data/inferna.db

# Restart services
docker compose up -d
```

## Troubleshooting

### Worker cannot connect to server

**Symptoms**: Worker logs show connection refused errors

**Solutions**:
1. Verify server is running: `docker compose ps server`
2. Check server logs: `docker compose logs server`
3. Verify network connectivity: `docker compose exec worker ping server`
4. Ensure `INFERNA_SERVER_HOST` is set to `server` (Docker service name)

### GPU not detected

**Symptoms**: Worker reports no GPUs or pynvml errors

**Solutions**:
1. Verify NVIDIA drivers: `nvidia-smi` on host
2. Check NVIDIA Container Toolkit: `docker run --rm --gpus all nvidia/cuda:12.0-base nvidia-smi`
3. Ensure GPU passthrough is configured in `docker-compose.yml`
4. Check worker logs: `docker compose logs worker`

### Database locked errors

**Symptoms**: Server logs show database locked errors

**Solutions**:
1. Ensure only one server instance is running
2. Check file permissions: `ls -la data/inferna.db`
3. Restart services: `docker compose restart server`

### High memory usage

**Symptoms**: OOM kills or high memory pressure

**Solutions**:
1. Reduce `tensor_parallel_size` in deployment config
2. Limit concurrent requests with rate limiting
3. Monitor VRAM usage via dashboard
4. Undeploy unused models: `DELETE /api/v1/deployments/{id}`

### CORS errors in browser

**Symptoms**: Frontend cannot connect to API

**Solutions**:
1. Verify `INFERNA_CORS_ORIGIN` matches frontend URL
2. For development: `INFERNA_CORS_ORIGIN=http://localhost:5173`
3. For production: `INFERNA_CORS_ORIGIN=https://your-domain.com`

## Production Considerations

### Security

- Change default registration token
- Enable TLS for external communication
- Restrict network access to internal services
- Use secrets management for sensitive values

### High Availability

- Deploy multiple server instances with PostgreSQL
- Use Redis for distributed event bus
- Implement worker affinity and failover
- Configure health checks and auto-restart

### Scaling

- Horizontal worker scaling (add more nodes)
- Vertical scaling (more GPUs per node)
- Load balancing across multiple servers
- Model sharding for large models

### Monitoring

- Integrate with Prometheus/Grafana
- Centralized logging (ELK stack)
- Alert on node failures and resource thresholds
- Track inference latency and throughput
