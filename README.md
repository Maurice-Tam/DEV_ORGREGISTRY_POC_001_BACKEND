# Backend - Azure Functions (Primary Backend)

Azure Functions backend for the Organization Registry application.

## Overview

This is the **primary backend** for both local development and production deployment. It replaces the FastAPI implementation with Azure Functions HTTP triggers.

## Quick Start

### Prerequisites

- Python 3.11
- Azure Functions Core Tools (`func` CLI)
- pip

### Install Dependencies

```bash
cd backend
pip install -r requirements.txt
```

### Run the Server Locally

From the backend directory:
```bash
func start
```

The server will start on http://localhost:7071/

### Access API Endpoints

Base URL: http://localhost:7071/api/

Example:
- http://localhost:7071/api/list
- http://localhost:7071/api/metadata
- http://localhost:7071/api/entities

## Architecture

### Data Loading

Data is loaded from `/backend/data/` directory on startup:
- `entities.json` - Organizations and Sites with addresses
- `entity_relationships.json` - Parent-child relationships
- `audit_log.json` - Audit trail

All data is indexed in memory for O(1) lookups by ID, type, and relationships.

### Configuration Files

- **function_app.py** - Main application with all HTTP endpoints
- **host.json** - Azure Functions runtime configuration
- **local.settings.json** - Local environment variables (not committed)
- **.funcignore** - Files to exclude from deployment
- **requirements.txt** - Python dependencies

### Environment Variables

Set in `local.settings.json`:
- `FUNCTIONS_WORKER_RUNTIME` - Set to "python"
- `AZURE_STORAGE_CONNECTION_STRING` - (Optional) For Azure Storage integration
- `AZURE_STORAGE_CONTAINER_NAME` - (Optional) Default: "orgregistry-data"
- `AZURE_STORAGE_CACHE_TTL` - (Optional) Cache TTL in seconds

## API Endpoints

All endpoints are prefixed with `/api/`:

### Entity Operations
- `GET /api/entities` - All entities with pagination (skip, limit)
- `GET /api/entities/{organization_id}` - Single entity by ID
- `GET /api/entities/type/{entity_type}` - Filter by "Organization" or "Site"
- `GET /api/entity/{organization_id}` - Entity details with related sites
- `GET /api/list` - Frontend-compatible format with filters

### Relationship Operations
- `GET /api/relationships` - All parent-child relationships
- `GET /api/relationships/parent/{parent_id}` - Children of parent
- `GET /api/relationships/child/{child_id}` - Parents of child

### Audit Log Operations (Full CRUD)
- `GET /api/audit-logs` - All logs with pagination
- `GET /api/audit-logs/{audit_log_id}` - Single audit log by ID
- `GET /api/audit-logs/entity/{entity_id}` - Audit logs for specific entity
- `POST /api/audit-logs` - Create new audit log entry
- `PUT /api/audit-logs/{audit_log_id}` - Update audit log entry
- `DELETE /api/audit-logs/{audit_log_id}` - Delete audit log entry

### Metadata
- `GET /api/metadata` - Dataset metadata

## Testing

```bash
# Test metadata endpoint
curl http://localhost:7071/api/metadata

# Test list endpoint
curl "http://localhost:7071/api/list?limit=10"

# Test entity by ID
curl http://localhost:7071/api/entities/1

# Test audit logs
curl "http://localhost:7071/api/audit-logs?limit=5"
```

## Deployment

Deploy to Azure Functions:

```bash
# Login to Azure
az login

# Deploy to Azure Functions
func azure functionapp publish func-orgregistry-dev-002
```

## Differences from FastAPI Backend

The FastAPI backend has been moved to `/fastapi/` as an alternative for local development.

| Feature | Azure Functions (`/backend/`) | FastAPI (`/fastapi/`) |
|---------|-------------------------------|----------------------|
| **Primary Use** | Production + Local Dev | Alternative Local Dev |
| **Framework** | Azure Functions | FastAPI + uvicorn |
| **Port** | 7071 (local) | 8002 |
| **Startup** | `func start` | `python -m uvicorn main:app` |
| **Deployment** | Azure Functions | Azure App Service |
| **Route Prefix** | `/api/` | `/` |

Both backends implement identical functionality and use the same data files.

## Next Steps

See `/md/VERSION2.md` for the migration plan to Azure Storage with SAS tokens.
