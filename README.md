# RiboceptorsDB

Master's Thesis: Design and implementation of a prototype database of RNA riboceptors.

## Overview

The containerized application lives in `riboceptordb/` and runs three services via Docker Compose:

| Service | Container Name | Stack | Host Port | Description |
| --- | --- | --- | --- | --- |
| `db` | `riboceptordb_postgres` | PostgreSQL 16 (Alpine) | `5432` | Relational database initialized from `database/init/01_riboceptordb.sql` |
| `backend` | `riboceptordb_backend` | FastAPI + SQLAlchemy 2.0 (Python 3.12) | `8000` | REST API, domain logic, and automatic initial data seeding |
| `frontend` | `riboceptordb_frontend` | Nginx + Alpine.js | `3000` | Web UI served on port `3000` and reverse-proxying `/api/` to `backend:8000` |

---

## Running with Docker

You can run the entire RiboceptorDB prototype locally with Docker-**no local installation of Python, Node.js, or PostgreSQL is required**.

### Prerequisites

- **Docker**:
  - **Windows / macOS:** [Docker Desktop](https://www.docker.com/products/docker-desktop/) (includes Docker Compose). Make sure Docker Desktop is open and running before executing the commands below.
  - **Linux:** [Docker Engine](https://docs.docker.com/engine/install/) with the [Docker Compose plugin](https://docs.docker.com/compose/install/).
- **Git:** [Git](https://git-scm.com/downloads) (to clone the repository).

### 1. Clone & Configure

Clone the repository and navigate to the `riboceptordb` directory where `docker-compose.yml` is located:

```bash
git clone https://github.com/hkereb/RiboceptorsDB.git
cd RiboceptorsDB/riboceptordb
```

Create a local `.env` file from the provided template (required by `docker-compose.yml` for the `db` and `backend` services):

- **macOS / Linux / Git Bash:**
  ```bash
  cp .env.example .env
  ```
- **Windows (PowerShell):**
  ```powershell
  Copy-Item .env.example .env
  ```

The default credentials in `.env.example` work out of the box for local use. Optionally, open `.env` and set `NCBI_EMAIL` to your own email address (recommended by NCBI E-utilities when fetching taxonomy metadata).

### 2. Build & Start

Build the images and start all three containers:

```bash
docker compose up --build
```

To run the stack in the background (detached mode), add `-d`:

```bash
docker compose up --build -d
```

### 3. Access the Application

Once the containers are running, open these local URLs in your browser:

- **Web Application (Frontend):** http://localhost:3000
- **Interactive API Docs (Swagger UI):** http://localhost:8000/docs
- **Backend Health Check:** http://localhost:8000/api/health

**Verify everything started properly:**
1. Check that all three services (`db`, `backend`, `frontend`) are `Up` (and `db` is `healthy`):
   ```bash
   docker compose ps
   ```
2. Open http://localhost:8000/api/health - you should see a JSON response like `{"status":"healthy","schema_version":"1.6"}`.
3. Open http://localhost:3000 - the search table should display the seeded riboceptor entries.

### 4. Common Operations

Run these commands from inside `RiboceptorsDB/riboceptordb`:

- **Stop containers (keeps database data intact):**
  ```bash
  docker compose down
  ```
- **View live logs for all services (press `Ctrl+C` to exit):**
  ```bash
  docker compose logs -f
  ```
- **View logs for a single service (e.g., backend):**
  ```bash
  docker compose logs -f backend
  ```
- **Clean database reset** (required after SQL schema or seed data changes so PostgreSQL re-runs `01_riboceptordb.sql` and re-seeds):
  ```bash
  docker compose down -v
  docker compose up --build
  ```

