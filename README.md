# FootprintX Backend

Open-Source Intelligence Aggregation Platform — FastAPI implementation.

## Stack

- Python 3.12
- FastAPI
- Pydantic v2
- SQLAlchemy 2.0 (async) + SQLite
- httpx (async HTTP client)
- pytest

## Repository scope

Work exclusively inside `backend/`. The frontend lives in its own repository.

## Installation

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

## Configuration

Copy `.env.example` to `.env` and adjust values as needed. Never commit `.env`.

```bash
cp .env.example .env
```

## Running the server

```bash
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

API documentation: http://127.0.0.1:8000/docs

## Running tests

```bash
pytest
```

## API contract

Endpoints compatible with the existing React frontend:

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/investigations` | Create and run an investigation |
| GET | `/api/v1/investigations` | List investigations |
| GET | `/api/v1/investigations/{id}` | Get an investigation |
| GET | `/api/v1/investigations/{id}/results` | Get investigation results |
| GET | `/api/v1/investigations/{id}/export` | Export investigation as JSON |
| GET | `/api/v1/connectors` | List discovery connectors |

## Connector architecture

Each discovery source is an independently replaceable module implementing `app.connectors.base.BaseConnector`. A failure in one connector never terminates the entire investigation.

## Responsible use

Only publicly accessible information and authorized APIs are in scope. No authentication bypass, private account access, credential harvesting, or unauthorized breach-data searches.
