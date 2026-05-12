# Architecture

Inferna is a distributed GPU cluster orchestration platform designed to unite GPU servers across geographic locations into a single compute cluster for LLM inference.

## System Overview

```
┌──────────────────────────────────────────────────────────────────────┐
│                         Control Plane (Server)                       │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐ │
│  │  FastAPI    │  │   gRPC      │  │   SQLite    │  │   Event     │ │
│  │  REST API   │  │   Server    │  │  Database   │  │    Bus      │ │
│  │  :8000      │  │  :50051     │  │             │  │             │ │
│  └─────────────┘  └─────────────┘  └─────────────┘  └─────────────┘ │
└────────────────────────────┬─────────────────────────────────────────┘
                             │
              ┌──────────────┼──────────────┐
              │              │              │
         gRPC │         gRPC │         gRPC │
        ◄─────┘         ◄─────┘         ◄─────┘
              │              │              │
    ┌─────────▼──────┐ ┌────▼────────┐ ┌──▼──────────┐
    │   Worker 1     │ │  Worker 2   │ │  Worker N   │
    │  ┌──────────┐  │ │ ┌─────────┐ │ │ ┌─────────┐ │
    │  │  vLLM    │  │ │ │  vLLM   │ │ │ │  vLLM   │ │
    │  │  Engine  │  │ │ │  Engine │ │ │ │  Engine │ │
    │  └──────────┘  │ │ └─────────┘ │ │ └─────────┘ │
    │  ┌──────────┐  │ │ ┌─────────┐ │ │ ┌─────────┐ │
    │  │   GPU    │  │ │ │   GPU   │ │ │ │   GPU   │ │
    │  │  Monitor │  │ │ │  Monitor│ │ │ │  Monitor│ │
    │  └──────────┘  │ │ └─────────┘ │ │ └─────────┘ │
    └────────────────┘ └─────────────┘ └─────────────┘
              │
              │ SSE (Server-Sent Events)
              ▼
    ┌─────────────────────┐
    │    Web Dashboard    │
    │   (React + Vite)    │
    │      Port 8080      │
    └─────────────────────┘
```

## Components

### 1. Control Plane Server

The central orchestrator managing the cluster state and coordinating workers.

**Technologies**: FastAPI, gRPC (asyncio), SQLAlchemy (aiosqlite), structlog

**Responsibilities**:
- REST API for cluster management (nodes, models, deployments)
- gRPC server for worker communication
- SQLite database for persistent state
- Event bus for real-time updates via SSE
- OpenAI-compatible inference proxy

**Key Modules**:
```
server/inferna_server/
├── api/              # REST API endpoints
│   ├── health.py     # Health check
│   ├── nodes.py      # Node management
│   ├── models.py     # Model registration
│   ├── deployments.py# Deployment management
│   ├── openai.py     # OpenAI proxy
│   └── sse.py        # Server-Sent Events
├── grpc_server/      # gRPC server implementation
├── models/           # SQLAlchemy ORM models
├── services/         # Business logic layer
├── scheduler/        # Placement scheduler
└── proto/            # Compiled protobuf definitions
```

### 2. Worker Agent

Lightweight agent running on each GPU node, managing vLLM engine and reporting metrics.

**Technologies**: asyncio, grpcio, pynvml (NVIDIA ML), subprocess

**Responsibilities**:
- Register with control plane using token authentication
- Send periodic heartbeats with GPU metrics
- Execute deployment commands from server
- Manage vLLM engine as subprocess
- Stream engine logs back to server

**Key Modules**:
```
worker/inferna_worker/
├── engine/           # vLLM subprocess manager
│   └── vllm.py       # Engine lifecycle
├── grpc_client/      # gRPC client to server
│   └── client.py     # Connection management
├── monitor/          # GPU monitoring
│   └── gpu.py        # NVML metrics collection
└── heartbeat/        # Heartbeat loop
    └── loop.py       # Periodic metric reporting
```

### 3. Web Dashboard

Real-time monitoring dashboard for cluster visualization.

**Technologies**: React 18, Vite, TailwindCSS, Recharts

**Features**:
- Node list with status and GPU details
- Real-time metrics via SSE (utilization, VRAM, temperature)
- Deployment management UI
- Chat playground for testing models

## Communication Protocols

### gRPC (Server ↔ Worker)

Bidirectional communication for control plane operations:

| Method | Direction | Purpose |
|--------|-----------|---------|
| `Register` | Worker → Server | Node registration with token |
| `Heartbeat` | Worker → Server | Periodic metrics + command reception |
| `StreamLogs` | Worker → Server | vLLM log streaming |

**Heartbeat Flow**:
```
Worker                          Server
  │                               │
  │──── Heartbeat(metrics) ──────►│
  │                               │ Store metrics
  │                               │ Check pending commands
  │◄──── Commands[] ──────────────│
  │                               │
  │  Execute commands             │
  │  (deploy, undeploy, etc.)     │
```

### REST (Client ↔ Server)

Management API for external clients:

- `/health` — Health check
- `/api/v1/nodes` — Node management
- `/api/v1/models` — Model registration
- `/api/v1/deployments` — Deployment management
- `/api/v1/events` — SSE endpoint for real-time updates
- `/v1/chat/completions` — OpenAI-compatible inference

### SSE (Server → Dashboard)

Push-based real-time updates:

```
Server                          Dashboard
  │                               │
  │──── event: node.update ──────►│
  │──── event: node.metric ──────►│
  │──── event: deployment.update ─►│
  │──── event: cluster.alert ────►│
  │                               │
```

**Event Types**:
- `node.update` — Node registration or status change
- `node.metric` — Periodic metric snapshot
- `deployment.update` — Deployment status transition
- `cluster.alert` — Cluster-level alerts (e.g., node offline)

## Data Flows

### Worker Registration

```
1. Worker boots
   └─► Read config (YAML or env vars)
       └─► Initialize GPU monitor (pynvml)
           └─► Collect node info (hostname, GPUs, CPU, RAM)

2. gRPC registration
   └─► Send RegisterRequest(node_info, token)
       └─► Server validates token
           └─► Create Node record in database
               └─► Return node_id
                   └─► Worker stores node_id for heartbeats
```

### Heartbeat Loop

```
Every 5 seconds (configurable):

Worker:
  1. Collect GPU metrics (util%, VRAM, temp)
  2. Collect CPU/RAM metrics
  3. Create MetricSnapshot proto
  4. Send HeartbeatRequest(node_id, metrics)

Server:
  1. Receive heartbeat
  2. Update Node.last_seen_at
  3. Store MetricSnapshot in database
  4. Publish node.metric event to EventBus
  5. Check for pending commands
  6. Return Command[] in HeartbeatResponse

Worker:
  7. Execute any pending commands
     (DEPLOY_MODEL, UNLOAD_MODEL, etc.)
```

### Model Deployment

```
1. Client creates deployment
   POST /api/v1/deployments
   └─► Server validates model exists
       └─► Scheduler checks node resources
           └─► Create Deployment record (PENDING)
               └─► Queue DEPLOY_MODEL gRPC command

2. Worker receives command (via heartbeat response)
   └─► Download model from HuggingFace
       └─► Start vLLM subprocess
           └─► Health check loop (port 8000)
               └─► Update Deployment status (READY)
                   └─► Report via next heartbeat
```

### Inference Request

```
1. Client sends chat request
   POST /v1/chat/completions
   └─► Server finds deployment by model name
       └─► Get worker node and vLLM port
           └─► Proxy request to worker:vLLM
               └─► Stream response chunks back to client

2. Streaming mode (stream: true)
   └─► Server receives SSE chunks from vLLM
       └─► Parse "data: " prefix
           └─► Forward each chunk immediately
               └─► Client accumulates response
```

## Database Schema

### Tables

**Node** — Registered GPU nodes
```sql
CREATE TABLE node (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    hostname TEXT NOT NULL,
    ip TEXT,
    geolocation TEXT,
    cpu_cores INTEGER,
    ram_gb REAL,
    cuda_version TEXT,
    status TEXT NOT NULL,  -- online, offline, draining
    last_seen_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

**GPU** — GPU devices per node
```sql
CREATE TABLE gpu (
    id TEXT PRIMARY KEY,
    node_id TEXT REFERENCES node(id),
    model TEXT NOT NULL,
    vram_total_gb REAL NOT NULL,
    vram_used_gb REAL,
    util_percent REAL,
    uuid TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

**ModelMetadata** — Registered model definitions
```sql
CREATE TABLE model_metadata (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    hf_repo_id TEXT NOT NULL,
    format TEXT NOT NULL,  -- safetensors, gguf, etc.
    param_count INTEGER NOT NULL,
    required_vram_gb REAL NOT NULL,
    config_json TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

**Deployment** — Model deployments on nodes
```sql
CREATE TABLE deployment (
    id TEXT PRIMARY KEY,
    model_id TEXT REFERENCES model_metadata(id),
    node_id TEXT REFERENCES node(id),
    status TEXT NOT NULL,  -- pending, loading, ready, failed
    engine_config_json TEXT,
    vllm_port INTEGER,
    started_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

**MetricSnapshot** — Time-series metrics
```sql
CREATE TABLE metric_snapshot (
    id TEXT PRIMARY KEY,
    node_id TEXT REFERENCES node(id),
    gpu_util_percent REAL,
    vram_used_gb REAL,
    vram_total_gb REAL,
    cpu_percent REAL,
    ram_used_gb REAL,
    timestamp INTEGER NOT NULL  -- Unix epoch millis
);
```

## Technology Choices

### Why gRPC for Control Plane?

- **Bidirectional streaming**: Heartbeat loop with command piggybacking
- **Binary efficiency**: Lower overhead than JSON for frequent metrics
- **Strong typing**: Protobuf schema ensures contract stability
- **Async support**: `grpc.aio` integrates with asyncio stack

### Why SQLite for MVP?

- **Zero configuration**: No external database dependency
- **aiosqlite**: Full async support with SQLAlchemy
- **Easy migration**: SQLAlchemy abstraction simplifies PostgreSQL migration
- **Sufficient for MVP**: Single control plane, moderate worker count

### Why vLLM as Subprocess?

- **Isolation**: Engine crashes don't take down worker agent
- **Independent lifecycle**: Can restart engine without restarting worker
- **Standard interface**: HTTP API matches vLLM upstream
- **Health monitoring**: Simple HTTP health checks

### Why SSE for Dashboard?

- **Simplicity**: No WebSocket complexity
- **Browser native**: Built-in EventSource API
- **Auto-reconnect**: Browser handles reconnection
- **Unidirectional**: Perfect for push-only updates

## Security Considerations

### Authentication

- **Worker registration**: Pre-shared token (`INFERNA_REGISTRATION_TOKEN`)
- **API access**: No authentication in MVP (internal network assumed)
- **Post-MVP**: JWT tokens, API keys, mTLS for gRPC

### Network

- **gRPC**: Plaintext in MVP (internal Docker network)
- **REST**: No TLS in MVP
- **Post-MVP**: TLS for all external communication

### Rate Limiting

- **In-memory sliding window**: 60 requests per minute per client
- **Per-endpoint**: Configurable limits
- **Post-MVP**: Redis-backed distributed rate limiting

## Scalability

### Current Limits (MVP)

- Single control plane instance
- SQLite database (single writer)
- In-memory event bus (no persistence)
- In-memory rate limiting

### Post-MVP Scaling

- **Horizontal control plane**: PostgreSQL with read replicas
- **Distributed event bus**: Redis Pub/Sub
- **Worker sharding**: Multiple control planes with worker affinity
- **Model caching**: P2P shard distribution across workers
