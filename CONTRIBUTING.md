# Contributing to Inferna

Welcome! Inferna is an open-source GPU cluster management system currently in **MVP/alpha stage**. We appreciate your interest in contributing.

## Project Status

This project is under active development. Expect breaking changes as we work toward a stable release.

## How to Report Bugs

Found a bug? Please open a [GitHub issue](https://github.com/inferna/inferna/issues) with:

- A clear, descriptive title
- Steps to reproduce the issue
- Expected vs actual behavior
- Environment details (OS, Python version, GPU info)
- Logs or error messages if applicable

## Suggesting Features

Have an idea? We'd love to hear it:

- Open a [GitHub discussion](https://github.com/inferna/inferna/discussions) for broader conversations
- Or create a [GitHub issue](https://github.com/inferna/inferna/issues) for specific feature requests

## Development Setup

### Prerequisites

- Python 3.10 or higher
- Node.js 20 or higher
- Docker (optional, for containerized deployments)
- NVIDIA GPU and drivers (optional, for GPU worker testing)

### Installation

1. Clone the repository:
   ```bash
   git clone https://github.com/inferna/inferna.git
   cd inferna
   ```

2. Install the server:
   ```bash
   cd server
   pip install -e .
   ```

3. Install the worker:
   ```bash
   cd worker
   pip install -e .
   ```

4. Install the frontend:
   ```bash
   cd frontend
   npm install
   ```

5. Generate gRPC protocol buffers:
   ```bash
   python -m grpc_tools.protoc --python_out=. --grpc_python_out=. --pyi_out=. proto/cluster.proto
   ```

## Code Style

### Python

We use [Ruff](https://docs.astral.sh/ruff/) for linting and formatting:

```bash
# Install ruff
pip install ruff

# Format code
ruff format .

# Lint code
ruff check .
```

Configuration:
- Line length: 100 characters
- Target: Python 3.10+

### Frontend (TypeScript)

- Strict TypeScript mode enabled
- Follow existing patterns in the codebase
- Run `npm run lint` before committing

## Testing

Run tests before submitting a pull request:

```bash
# Server tests
cd server
pytest

# Worker tests
cd worker
pytest

# Integration tests
pytest tests/integration/
```

## Pull Request Process

1. **Fork and branch**: Create a feature branch from `main`
   ```bash
   git checkout -b feat/your-feature-name
   ```

2. **Write tests**: Add tests for new features or bug fixes

3. **Run lint and tests**: Ensure everything passes
   ```bash
   ruff check . && ruff format . && pytest
   ```

4. **Keep PRs focused**: Each PR should address a single concern

5. **Update documentation**: Add or update docs as needed

6. **Submit**: Open a pull request with a clear description of changes

## Commit Guidelines

We follow [Conventional Commits](https://www.conventionalcommits.org/):

- `feat:` - New features
- `fix:` - Bug fixes
- `docs:` - Documentation changes
- `test:` - Adding or updating tests
- `refactor:` - Code refactoring (no behavior change)
- `chore:` - Maintenance tasks

Examples:
```
feat: add GPU memory monitoring endpoint
fix: resolve race condition in worker heartbeat
docs: update installation instructions
test: add integration tests for health service
```

## Community

Join the Inferna community:

- [GitHub Discussions](https://github.com/inferna/inferna/discussions) — Ask questions, share ideas, and connect with other users
- [Discord](https://discord.gg/inferna) — Real-time chat with the community
- [Telegram](https://t.me/inferna) — Group chat and updates
- [Twitter/X](https://twitter.com/inferna) — Announcements and news

See [COMMUNITY.md](./COMMUNITY.md) for a full list of community channels.

## Questions?

Feel free to open an issue or discussion if you have questions about contributing. We're happy to help!
