# API Reference

Complete API documentation for Inferna cluster management and inference.

## Base URLs

| Environment | URL |
|-------------|-----|
| Local (Docker) | `http://localhost:8000` |
| Local (Dev) | `http://localhost:8000` |
| Production | `http://<server-host>:8000` |

## Authentication

MVP does not require authentication for REST API endpoints. Workers authenticate via pre-shared token over gRPC.

---

## Health Check

### `GET /health`

Check server health status.

**Response**
```json
{
  "status": "ok"
}
```

**Example**
```bash
curl http://localhost:8000/health
```

---

## Nodes API

### `GET /api/v1/nodes`

List all registered GPU nodes.

**Response**
```json
[
  {
    "id": "node-abc123",
    "name": "worker-1",
    "hostname": "gpu-server-01",
    "ip": "192.168.1.100",
    "geolocation": "us-east-1",
    "cpu_cores": 16,
    "ram_gb": 64.0,
    "cuda_version": "12.1",
    "status": "online",
    "last_seen_at": "2026-05-11T10:30:00Z",
    "created_at": "2026-05-11T09:00:00Z",
    "gpus": [
      {
        "id": "gpu-xyz789",
        "model": "NVIDIA A100",
        "vram_total_gb": 80.0,
        "vram_used_gb": 16.5,
        "util_percent": 45.2,
        "uuid": "GPU-12345678-abcd-efgh"
      }
    ]
  }
]
```

**Example**
```bash
curl http://localhost:8000/api/v1/nodes
```

### `GET /api/v1/nodes/{node_id}`

Get details for a specific node.

**Response**
```json
{
  "id": "node-abc123",
  "name": "worker-1",
  "hostname": "gpu-server-01",
  "ip": "192.168.1.100",
  "geolocation": "us-east-1",
  "cpu_cores": 16,
  "ram_gb": 64.0,
  "cuda_version": "12.1",
  "status": "online",
  "last_seen_at": "2026-05-11T10:30:00Z",
  "created_at": "2026-05-11T09:00:00Z",
  "gpus": [
    {
      "id": "gpu-xyz789",
      "model": "NVIDIA A100",
      "vram_total_gb": 80.0,
      "vram_used_gb": 16.5,
      "util_percent": 45.2,
      "uuid": "GPU-12345678-abcd-efgh"
    }
  ]
}
```

**Example**
```bash
curl http://localhost:8000/api/v1/nodes/node-abc123
```

**404 Not Found**
```json
{
  "detail": "Node not found"
}
```

### `GET /api/v1/nodes/{node_id}/metrics`

Get recent metric snapshots for a node.

**Query Parameters**
| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `limit` | int | 100 | Number of snapshots to return (1-1000) |

**Response**
```json
[
  {
    "id": "metric-001",
    "node_id": "node-abc123",
    "gpu_util_percent": 45.2,
    "vram_used_gb": 16.5,
    "vram_total_gb": 80.0,
    "cpu_percent": 23.1,
    "ram_used_gb": 32.5,
    "timestamp": 1715424600000
  },
  {
    "id": "metric-002",
    "node_id": "node-abc123",
    "gpu_util_percent": 47.8,
    "vram_used_gb": 16.8,
    "vram_total_gb": 80.0,
    "cpu_percent": 24.3,
    "ram_used_gb": 32.8,
    "timestamp": 1715424605000
  }
]
```

**Example**
```bash
curl "http://localhost:8000/api/v1/nodes/node-abc123/metrics?limit=50"
```

---

## Models API

### `GET /api/v1/models`

List all registered model metadata.

**Response**
```json
[
  {
    "id": "model-xyz789",
    "name": "Qwen2.5-7B",
    "hf_repo_id": "Qwen/Qwen2.5-7B-Instruct",
    "format": "safetensors",
    "param_count": 7000000000,
    "required_vram_gb": 16.0,
    "config_json": "{\"temperature\": 0.7}",
    "created_at": "2026-05-11T09:00:00Z"
  }
]
```

**Example**
```bash
curl http://localhost:8000/api/v1/models
```

### `POST /api/v1/models`

Register a new model metadata entry.

**Request Body**
```json
{
  "name": "Qwen2.5-7B",
  "hf_repo_id": "Qwen/Qwen2.5-7B-Instruct",
  "format": "safetensors",
  "param_count": 7000000000,
  "required_vram_gb": 16.0,
  "config_json": "{\"temperature\": 0.7}"
}
```

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `name` | string | Yes | Unique model name |
| `hf_repo_id` | string | Yes | HuggingFace repository ID |
| `format` | string | Yes | Model format (safetensors, gguf, etc.) |
| `param_count` | int | Yes | Number of parameters |
| `required_vram_gb` | float | Yes | VRAM required for inference |
| `config_json` | string | No | JSON string with model config |

**Response** (201 Created)
```json
{
  "id": "model-xyz789",
  "name": "Qwen2.5-7B",
  "hf_repo_id": "Qwen/Qwen2.5-7B-Instruct",
  "format": "safetensors",
  "param_count": 7000000000,
  "required_vram_gb": 16.0,
  "config_json": "{\"temperature\": 0.7}",
  "created_at": "2026-05-11T09:00:00Z"
}
```

**Example**
```bash
curl -X POST http://localhost:8000/api/v1/models \
  -H "Content-Type: application/json" \
  -d '{
    "name": "Qwen2.5-7B",
    "hf_repo_id": "Qwen/Qwen2.5-7B-Instruct",
    "format": "safetensors",
    "param_count": 7000000000,
    "required_vram_gb": 16.0
  }'
```

---

## Deployments API

### `GET /api/v1/deployments`

List all deployments.

**Response**
```json
[
  {
    "id": "deploy-abc123",
    "model_id": "model-xyz789",
    "node_id": "node-abc123",
    "status": "ready",
    "started_at": "2026-05-11T10:00:00Z",
    "created_at": "2026-05-11T09:55:00Z"
  }
]
```

**Example**
```bash
curl http://localhost:8000/api/v1/deployments
```

### `POST /api/v1/deployments`

Create a new deployment.

**Request Body**
```json
{
  "model_id": "model-xyz789",
  "node_id": "node-abc123",
  "engine_config": {
    "quantization": null,
    "tensor_parallel_size": 1
  }
}
```

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `model_id` | string | Yes | ID of registered model |
| `node_id` | string | Yes | Target node ID |
| `engine_config` | object | No | vLLM engine configuration |
| `engine_config.quantization` | string | No | Quantization method (awq, gptq, null) |
| `engine_config.tensor_parallel_size` | int | No | Tensor parallelism (default: 1) |

**Response** (202 Accepted)
```json
{
  "id": "deploy-abc123",
  "status": "pending"
}
```

**400 Bad Request** (Insufficient resources)
```json
{
  "detail": "Insufficient VRAM on node node-abc123: required 16.0 GB, available 8.5 GB"
}
```

**Example**
```bash
curl -X POST http://localhost:8000/api/v1/deployments \
  -H "Content-Type: application/json" \
  -d '{
    "model_id": "model-xyz789",
    "node_id": "node-abc123",
    "engine_config": {
      "tensor_parallel_size": 1
    }
  }'
```

### `DELETE /api/v1/deployments/{deployment_id}`

Undeploy a model from a node.

**Response** (202 Accepted)
```json
{
  "id": "deploy-abc123",
  "status": "unloading"
}
```

**Example**
```bash
curl -X DELETE http://localhost:8000/api/v1/deployments/deploy-abc123
```

---

## Events API

### `GET /api/v1/events`

Server-Sent Events endpoint for real-time cluster updates.

**Response Content-Type**: `text/event-stream`

**Event Format**
```
event: <event_type>
data: <json_payload>

```

**Event Types**

| Type | Description |
|------|-------------|
| `node.update` | Node registration or status change |
| `node.metric` | Periodic metric snapshot |
| `deployment.update` | Deployment status transition |
| `cluster.alert` | Cluster-level alert |

**Example Events**

Node update:
```
event: node.update
data: {"id": "node-abc123", "status": "online", "name": "worker-1"}

```

Node metric:
```
event: node.metric
data: {"node_id": "node-abc123", "gpu_util_percent": 45.2, "vram_used_gb": 16.5}

```

Deployment update:
```
event: deployment.update
data: {"id": "deploy-abc123", "status": "ready", "model_id": "model-xyz789"}

```

Cluster alert:
```
event: cluster.alert
data: {"level": "warning", "message": "Node node-abc123 has been offline for 30s"}

```

**Keepalive**

Server sends ping comments every 15 seconds:
```
: ping 1715424600

```

**JavaScript Client Example**
```javascript
const eventSource = new EventSource('http://localhost:8000/api/v1/events');

eventSource.addEventListener('node.update', (event) => {
  const node = JSON.parse(event.data);
  console.log('Node update:', node);
});

eventSource.addEventListener('node.metric', (event) => {
  const metrics = JSON.parse(event.data);
  console.log('Metrics:', metrics);
});

eventSource.addEventListener('deployment.update', (event) => {
  const deployment = JSON.parse(event.data);
  console.log('Deployment update:', deployment);
});

eventSource.addEventListener('cluster.alert', (event) => {
  const alert = JSON.parse(event.data);
  console.warn('Cluster alert:', alert);
});
```

---

## OpenAI-Compatible API

### `GET /v1/models`

List available models for inference (OpenAI-compatible).

**Response**
```json
{
  "object": "list",
  "data": [
    {
      "id": "deploy-abc123",
      "object": "model",
      "created": 1715424000,
      "owned_by": "inferna"
    }
  ]
}
```

**Example**
```bash
curl http://localhost:8000/v1/models
```

### `POST /v1/chat/completions`

Chat completion endpoint (OpenAI-compatible).

**Request Body**
```json
{
  "model": "deploy-abc123",
  "messages": [
    {"role": "system", "content": "You are a helpful assistant."},
    {"role": "user", "content": "Hello!"}
  ],
  "temperature": 0.7,
  "max_tokens": 2048,
  "stream": true
}
```

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `model` | string | Yes | Deployment ID |
| `messages` | array | Yes | Chat messages |
| `messages[].role` | string | Yes | `system`, `user`, or `assistant` |
| `messages[].content` | string | Yes | Message content |
| `temperature` | float | No | Sampling temperature (0-2, default: 0.7) |
| `max_tokens` | int | No | Max tokens to generate (default: 2048) |
| `stream` | boolean | No | Enable streaming (default: false) |

**Response (Non-streaming)**
```json
{
  "id": "chatcmpl-abc123",
  "object": "chat.completion",
  "created": 1715424600,
  "model": "deploy-abc123",
  "choices": [
    {
      "index": 0,
      "message": {
        "role": "assistant",
        "content": "Hello! How can I help you today?"
      },
      "finish_reason": "stop"
    }
  ],
  "usage": {
    "prompt_tokens": 12,
    "completion_tokens": 8,
    "total_tokens": 20
  }
}
```

**Response (Streaming)**
```
data: {"id":"chatcmpl-abc123","object":"chat.completion.chunk","created":1715424600,"model":"deploy-abc123","choices":[{"index":0,"delta":{"role":"assistant"},"finish_reason":null}]}

data: {"id":"chatcmpl-abc123","object":"chat.completion.chunk","created":1715424600,"model":"deploy-abc123","choices":[{"index":0,"delta":{"content":"Hello"},"finish_reason":null}]}

data: {"id":"chatcmpl-abc123","object":"chat.completion.chunk","created":1715424600,"model":"deploy-abc123","choices":[{"index":0,"delta":{"content":"!"},"finish_reason":null}]}

data: [DONE]

```

**Example (Non-streaming)**
```bash
curl http://localhost:8000/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "deploy-abc123",
    "messages": [
      {"role": "user", "content": "Hello!"}
    ],
    "temperature": 0.7
  }'
```

**Example (Streaming)**
```bash
curl http://localhost:8000/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "deploy-abc123",
    "messages": [
      {"role": "user", "content": "Hello!"}
    ],
    "stream": true
  }'
```

### `POST /v1/completions`

Text completion endpoint (OpenAI-compatible).

**Request Body**
```json
{
  "model": "deploy-abc123",
  "prompt": "Once upon a time",
  "max_tokens": 100,
  "stream": false
}
```

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `model` | string | Yes | Deployment ID |
| `prompt` | string | Yes | Text prompt |
| `max_tokens` | int | No | Max tokens to generate |
| `stream` | boolean | No | Enable streaming |

**Response**
```json
{
  "id": "cmpl-abc123",
  "object": "text_completion",
  "created": 1715424600,
  "model": "deploy-abc123",
  "choices": [
    {
      "text": ", there was a brave knight...",
      "index": 0,
      "finish_reason": "stop"
    }
  ],
  "usage": {
    "prompt_tokens": 4,
    "completion_tokens": 12,
    "total_tokens": 16
  }
}
```

**Example**
```bash
curl http://localhost:8000/v1/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "deploy-abc123",
    "prompt": "Once upon a time",
    "max_tokens": 100
  }'
```

---

## Error Responses

### Standard Error Format

```json
{
  "detail": "Error message describing what went wrong"
}
```

### Common HTTP Status Codes

| Code | Meaning | Example |
|------|---------|---------|
| 200 | OK | Successful GET request |
| 201 | Created | Model registered successfully |
| 202 | Accepted | Deployment request queued |
| 400 | Bad Request | Invalid request body, insufficient resources |
| 404 | Not Found | Node, model, or deployment not found |
| 429 | Too Many Requests | Rate limit exceeded |
| 500 | Internal Server Error | Server error |

### Rate Limiting

The server implements in-memory sliding window rate limiting (60 requests per minute per client).

**429 Response**
```json
{
  "detail": "Rate limit exceeded. Please try again later."
}
```
