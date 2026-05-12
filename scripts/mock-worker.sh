#!/usr/bin/env bash
set -euo pipefail

# Mock Worker - Simulates an Inferna worker node without GPU
# Useful for local development and integration testing.
# Usage: bash scripts/mock-worker.sh

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
cd "$PROJECT_DIR"

echo "=== Mock Worker ==="
echo "Simulating worker without GPU..."
echo ""

# Use worker venv if available, otherwise assume global install
if [ -f "worker/.venv/bin/activate" ]; then
    source worker/.venv/bin/activate
fi

# Set environment variables for mock mode
export INFERNA_NODE_NAME="${INFERNA_NODE_NAME:-mock-worker-1}"
export INFERNA_SERVER_HOST="${INFERNA_SERVER_HOST:-localhost}"
export INFERNA_SERVER_GRPC_PORT="${INFERNA_SERVER_GRPC_PORT:-50051}"
export INFERNA_REGISTRATION_TOKEN="${INFERNA_REGISTRATION_TOKEN:-inferna-dev-token}"
export INFERNA_LOG_LEVEL="${INFERNA_LOG_LEVEL:-DEBUG}"

echo "  Node name: $INFERNA_NODE_NAME"
echo "  Server:    $INFERNA_SERVER_HOST:$INFERNA_SERVER_GRPC_PORT"
echo "  GPU:       mock (no real GPU required)"
echo "  Log level: $INFERNA_LOG_LEVEL"
echo ""
echo "Starting worker..."
echo "(Press Ctrl+C to stop)"
echo ""

cd worker && python -m inferna_worker --mock-gpu
