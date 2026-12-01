# NetPulse: modern application development training

This repository contains the NetPulse FastAPI capstone exercises: a network-device API developed through hands-on work on application structure, asynchronous programming, SQLite persistence, and structured logging.

The runnable project is in **[fastapiCapstone-/](./fastapiCapstone-/)**. Run commands from that directory, not the repository root. See its [README](./fastapiCapstone-/README.md) for setup, API examples, testing, architecture, and limitations.

## Training progression

1. **API foundations:** Pydantic device and alert schemas, FastAPI routes, a service layer, a repository contract, and an in-memory implementation.
2. **Async programming:** a simulated asynchronous device probe and a standalone sequential-versus-concurrent timing example.
3. **SQLite persistence:** SQLAlchemy models, a request-scoped unit of work, persistent devices and alerts, atomic status transitions, and isolated database tests.
4. **Observability:** standard logging integration with structlog JSON events and validated request IDs for correlating application logs.

The original API uses SQLite by default; the in-memory repository remains available for tests and learning. The application is a training lab, not a production deployment template.

## Submission evidence

Open the self-contained [submission evidence](./fastapiCapstone-/submission-evidence.html) in a browser. It captures the Hands-on 3 endpoints, example devices and alerts, restart persistence, pytest output, commit, and ASGI note. The screenshots are a historical snapshot; subsequent logging and request-ID work is documented in the project README and Git history.

Do not submit `netpulse.db` or other local database files. They are ignored by Git.
