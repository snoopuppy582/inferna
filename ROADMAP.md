# Roadmap

## Current: MVP (v0.1.0) ✅
- [x] Control Plane server (FastAPI + gRPC)
- [x] Worker agent with GPU monitoring (pynvml)
- [x] vLLM engine subprocess manager
- [x] OpenAI-compatible API proxy with streaming
- [x] Real-time dashboard (React + SSE)
- [x] Docker Compose deployment
- [x] Comprehensive test suite

## Near-term (v0.2.0)
- [ ] JWT/API key authentication
- [ ] Multi-node model deployment (single replica per node)
- [ ] Model download progress tracking in UI
- [ ] Node geo-location map in dashboard
- [ ] Performance metrics (RPS, latency) in UI
- [ ] Automatic node selection for deployment

## Medium-term (v0.3.0)
- [ ] Redis-based rate limiting and caching
- [ ] Multiple vLLM replicas per model (load balancing)
- [ ] SGLang engine support
- [ ] Grafana dashboards + Prometheus metrics

## Post-MVP (Future)
- [ ] Pipeline parallelism across nodes
- [ ] P2P model shard distribution
- [ ] Kubernetes operator
- [ ] Multi-control-plane HA
- [ ] Model training / fine-tuning support

## Out of Scope (for now)
- Automatic model quantization
- Full JWT/OAuth (pre-shared token only for MVP)
- i18n / localization
- Automatic failover / autoscaling
