# How We Built a Distributed GPU Cluster for LLM Inference in 2 Weeks

Running large language models across multiple GPU servers shouldn't require a PhD in distributed systems. Yet most solutions today force you to choose between oversimplified single-node tools and enterprise-grade frameworks that need weeks to configure properly.

We built Inferna to fill this gap. In this post, I'll walk through the architecture decisions, implementation challenges, and lessons learned from building a distributed GPU cluster orchestrator in just two weeks.

## The Problem

The LLM inference landscape has a clear divide. On one side, you have vLLM, an excellent high-performance inference engine that works brilliantly on a single node. On the other, Ray Serve offers powerful distributed serving but requires significant configuration overhead and deep familiarity with Ray's ecosystem.

For developers with multiple GPU machines scattered across locations, a gaming PC at home, a workstation in the office, and maybe a cloud instance, there was no middle ground. No "one-command" solution that could unite these GPUs into a cohesive cluster for LLM inference.

The requirements were straightforward:

- Deploy models across any number of GPU nodes with minimal configuration
- Maintain an OpenAI-compatible API so existing tools and clients work out of the box
- Provide real-time visibility into cluster health and GPU utilization
- Support both development setups without authentication and production deployments with proper security

## Architecture Decision: Control Plane and Worker Agents

We settled on a classic control plane and worker agent architecture, optimized for simplicity and geographic distribution.

### Why FastAPI for the REST API

The control plane exposes a REST API for cluster management, model registration, and deployment orchestration. We chose FastAPI for several reasons:

- Built-in OpenAPI documentation at `/docs` and `/redoc`
- Native async support that pairs well with SQLAlchemy's async capabilities
- OpenAI compatibility layer that proxies `/v1/chat/completions` with Server-Sent Events streaming
- Familiar patterns for anyone who has worked with Python web frameworks

```python
from fastapi import FastAPI, Depends
from sqlalchemy.ext.asyncio import AsyncSession

app = FastAPI()

@app.post("/api/v1/models")
async def register_model(
    model_data: ModelCreate,
    db: AsyncSession = Depends(get_db)
):
    """Register a new model for deployment."""
    # Implementation handles model metadata storage
```

### Why gRPC for Worker Control

Worker communication needed to be efficient and bidirectional. gRPC gave us:

- HTTP/2 multiplexing for heartbeat streams without connection overhead
- Strong typing through Protocol Buffers
- Built-in support for streaming heartbeats and commands
- Efficient binary serialization for frequent metric updates

Each worker maintains a persistent gRPC stream to the control plane, sending heartbeats every few seconds with GPU utilization, VRAM availability, and loaded model information.

### Database Layer: SQLAlchemy Async with SQLite and PostgreSQL

We started with SQLite for development simplicity, using SQLAlchemy's async session support throughout:

```python
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

engine = create_async_engine(
    f"sqlite+aiosqlite:///{db_path}",
    echo=False,
    future=True
)
async_session = sessionmaker(
    engine, class_=AsyncSession, expire_on_commit=False
)
```

The abstraction layer means switching to PostgreSQL for production requires only a connection string change. Alembic migrations handle schema evolution.

### React and TypeScript for Real-Time Dashboard

The dashboard connects via Server-Sent Events to receive live metrics. React's component model and TypeScript's type safety made it straightforward to build a responsive UI that shows:

- Node health status with geographic distribution
- GPU utilization and VRAM usage per node
- Model deployment status and download progress
- Real-time request routing visualization

## Key Implementation Details

### OpenAI-Compatible Streaming API

The `/v1/chat/completions` endpoint proxies requests to the appropriate worker while maintaining SSE streaming:

```python
@app.post("/v1/chat/completions")
async def chat_completions(request: ChatCompletionRequest):
    """Proxy to worker with SSE streaming support."""
    # Route to node with loaded model
    # Stream chunks back to client as they arrive
```

This means any OpenAI SDK client works without modification. Switching from a local model to a distributed cluster becomes a configuration change rather than a code rewrite.

### gRPC Heartbeat System

Workers send heartbeats every 5 seconds containing GPU metrics:

```protobuf
message HeartbeatRequest {
    string node_id = 1;
    repeated GPUInfo gpus = 2;
    int32 loaded_model_count = 3;
    string geolocation = 4;
}
```

The control plane tracks these heartbeats and marks nodes as unhealthy if they miss three consecutive beats. This gives us automatic failure detection without complex consensus protocols.

### Auto-Scheduler Algorithm

The scheduler selects nodes using a weighted scoring system:

- **VRAM score (50 percent weight)**: Available VRAM divided by required VRAM. Nodes without enough memory are excluded entirely.
- **Load score (30 percent weight)**: One minus GPU utilization percentage. A lightly loaded node scores higher.
- **Geo score (20 percent weight)**: Exact geolocation match scores 1.0, mismatch scores 0.0, no preference scores 0.5.

```python
class AutoScheduler:
    async def schedule(
        self,
        db: AsyncSession,
        model_id: str,
        preferred_geolocation: str | None = None,
    ) -> tuple[str, dict]:
        # Fetch eligible nodes with sufficient VRAM
        # Calculate weighted scores
        # Return best node ID and resolved engine config
```

This approach balances resource efficiency with latency considerations. A model deployed in the same region as its users will consistently outperform a globally distributed alternative.

### JWT Authentication with Optional Mode

Production deployments need authentication. Development setups should work without it. We solved this with a configurable auth middleware:

```python
class AuthMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint):
        if not settings.auth_enabled:
            return await call_next(request)
        
        # Skip public paths like /health and /docs
        if request.url.path in PUBLIC_PATHS:
            return await call_next(request)
        
        # Validate JWT Bearer token
        # Set request.state.user for downstream handlers
```

When `auth_enabled` is false, the middleware passes through all requests. When enabled, it validates JWT tokens signed with HS256 and extracts user claims for audit logging.

## Challenges We Hit

### Python 3.10 Compatibility

We targeted Python 3.10 for broad compatibility, which meant:

- No `datetime.UTC` (use `datetime.timezone.utc` instead)
- No structural pattern matching (`match/case` statements)
- Some typing constructs required `from __future__ import annotations`

These constraints slowed initial development but ensured the codebase runs on widely deployed Python versions.

### Pyright False Positives with SQLAlchemy

SQLAlchemy's type hints can confuse static type checkers. A `Column[str]` doesn't always type-check as `str` in expressions. We worked around this with targeted `type: ignore` comments and explicit type annotations in model definitions.

### Windows and Linux Signal Handling

Development happens on Windows. Production runs on Linux. Signal handling differs significantly between platforms. We abstracted shutdown logic behind a platform-aware layer that uses `signal.signal` on Linux and graceful timeout handling on Windows.

## Results

After two weeks of focused development:

- **304 passing tests** covering API endpoints, scheduler logic, and worker communication
- **One-command deployment** via Docker Compose with GPU passthrough support
- **OpenAI-compatible API** that works with existing clients and SDKs
- **Real-time dashboard** showing cluster health, GPU metrics, and model status
- **JWT authentication** ready for production deployments

The entire stack runs from a single `docker compose up -d` command. Add a worker node with another command pointing to your control plane address.

## Lessons Learned and What's Next

### Start with CI/CD from Day One

We set up GitHub Actions early, running lint, type checking, and tests on every commit. This caught regressions before they compounded and gave us confidence to refactor aggressively.

### Database Migrations Matter

Starting with SQLite was fast, but we designed the ORM layer with PostgreSQL in mind. Using Alembic from the beginning meant schema changes were tracked and reversible.

### The Auto-Scheduler Can Get Smarter

Current scheduling is stateless. Future iterations will incorporate:

- Historical load patterns to predict capacity
- Model affinity to reduce download times
- Cost-aware placement for cloud deployments

### Kubernetes Operator on the Roadmap

Docker Compose works for small clusters. Kubernetes dominates enterprise deployments. A custom operator that manages Inferna resources natively in K8s is planned for the next major release.

## Try It Yourself

Inferna is open source and ready for experimentation. The codebase lives at [github.com/inferna/inferna](https://github.com/inferna/inferna). We welcome contributors interested in distributed systems, GPU optimization, and making LLM infrastructure more accessible.

The next frontier of AI infrastructure isn't just bigger models. It's smarter orchestration of the hardware we already have.
