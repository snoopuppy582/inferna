#!/usr/bin/env bash
set -euo pipefail

# Inferna Development Setup
# Run this once after cloning the repo.

echo "=== Inferna Dev Setup ==="
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
cd "$PROJECT_DIR"

# 1. Install server dependencies
echo "[1/5] Installing server dependencies..."
cd server
pip install --no-cache-dir -e ".[dev]"
cd ..

# 2. Install worker dependencies
echo "[2/5] Installing worker dependencies..."
cd worker
pip install --no-cache-dir -e ".[dev]"
cd ..

# 3. Install frontend dependencies
echo "[3/5] Installing frontend dependencies..."
cd frontend
npm install
cd ..

# 4. Compile protobuf definitions
echo "[4/5] Compiling protobuf definitions..."
python -m grpc_tools.protoc \
    --python_out=server/inferna_server/proto \
    --grpc_python_out=server/inferna_server/proto \
    --pyi_out=server/inferna_server/proto \
    -Iproto proto/cluster.proto
python -m grpc_tools.protoc \
    --python_out=worker/inferna_worker/proto \
    --grpc_python_out=worker/inferna_worker/proto \
    --pyi_out=worker/inferna_worker/proto \
    -Iproto proto/cluster.proto

# 5. Create data and config directories
echo "[5/5] Creating data directory..."
mkdir -p data

# Copy .env.example if .env doesn't exist
if [ ! -f .env ]; then
    cp .env.example .env
    echo "  -> Created .env from .env.example (edit as needed)"
else
    echo "  -> .env already exists, skipping"
fi

echo ""
echo "=== Setup Complete ==="
echo ""
echo "Start development servers (in separate terminals):"
echo "  Server:  cd server && uvicorn inferna_server.main:app --reload"
echo "  Worker:  bash scripts/mock-worker.sh"
echo "  Frontend: cd frontend && npm run dev"
echo ""
echo "Or run with Docker:"
echo "  docker compose up --build"
