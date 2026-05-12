# Known Issues

This document tracks technical debt and known issues in the Inferna project. Each issue is actionable and can be picked up by contributors.

---

## 1. In-memory Rate Limiter Doesn't Work at Scale

**Description:** The current rate limiter stores state in memory, causing it to reset on server restart and fail to coordinate across multiple processes.

**Impact:** Rate limiting is unreliable in production environments with multiple server instances or after restarts.

**Suggested Fix:** Implement Redis-based rate limiting with atomic operations.

**Difficulty:** Medium

**Related:** Phase 3.4 in strategy plan (Redis Integration)

---

## 2. Worker Health Check Missing

**Description:** The server has no mechanism to verify if a registered worker is alive outside of the heartbeat timeout window.

**Impact:** Dead workers may remain registered longer than necessary, leading to failed job assignments.

**Suggested Fix:** Add a `/health` endpoint to the worker and have the server periodically probe registered workers.

**Difficulty:** Easy

---

## 3. mTLS for gRPC Not Implemented

**Description:** Worker-server gRPC communication lacks mutual TLS authentication.

**Impact:** All worker-server traffic is unencrypted and vulnerable to interception or spoofing.

**Suggested Fix:** Add mutual TLS authentication to the gRPC channel with certificate exchange.

**Difficulty:** Hard

---

## 4. HTTPS Not Configured

**Description:** The application serves all traffic over plain HTTP.

**Impact:** All client-server communication is unencrypted, exposing sensitive data.

**Suggested Fix:** Add Let's Encrypt integration to the nginx configuration for automatic SSL certificate management.

**Difficulty:** Easy

---

## 5. No Pre-commit Hooks

**Description:** The project lacks pre-commit hooks to enforce code quality standards.

**Impact:** Developers can commit code that fails linting or contains trailing whitespace.

**Suggested Fix:** Add a pre-commit configuration with ruff and trailing whitespace checks.

**Difficulty:** Easy

---

## 6. Frontend Bundle Size Warning (>500KB)

**Description:** The frontend bundle exceeds 500KB, causing slower initial page loads.

**Impact:** Poor user experience on slow connections, higher bounce rates.

**Suggested Fix:** Implement code-splitting with `React.lazy()`, extract vendor chunks, and analyze bundle composition.

**Difficulty:** Medium

---

## 7. Worker test_vllm_engine Failure on Windows

**Description:** The `test_stop_force_kill` test fails consistently on Windows due to `asyncio.TimeoutError` vs `TimeoutError` incompatibility in Python 3.10.

**Impact:** CI/CD shows false failures on Windows runners, reducing confidence in test suite.

**Suggested Fix:** Fix Python 3.10 `TimeoutError` compatibility in the test.

**Difficulty:** Easy

---

## 8. Model Download Progress Not Tracked

**Description:** Users receive no feedback when deploying large models as the download progresses.

**Impact:** Poor user experience, uncertainty about deployment status.

**Suggested Fix:** Pipe model download progress through gRPC to SSE to the frontend progress indicator.

**Difficulty:** Hard

**Related:** Phase 1.5 in strategy plan

---

## 9. No Automatic DB Migrations on Startup

**Description:** The application does not automatically run database migrations on startup.

**Impact:** Users must manually run `alembic upgrade head` in production, risking schema mismatches.

**Suggested Fix:** Add an automatic migration check in `init_db()` that runs pending migrations on startup.

**Difficulty:** Easy

---

## 10. Worker Doesn't Auto-reconnect After Server Restart

**Description:** When the server restarts, workers do not automatically reconnect.

**Impact:** Workers go silent after server restarts, requiring manual intervention to restart them.

**Suggested Fix:** Implement exponential backoff reconnection logic in the worker gRPC client.

**Difficulty:** Medium

---
