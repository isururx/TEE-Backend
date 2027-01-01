# TEE Backend

FastAPI backend for **TEE — AI-Based Tea Disease Detection & Estate Management System**.

The service provides authentication and role-based access control, tea-leaf disease inference, plantation-block and worker management, tasks, attendance, inventory, supplier management, dashboards, analytics, and report generation.

## Architecture

- **API:** FastAPI, Python 3.12, REST/JSON
- **Persistence:** SQLAlchemy with PostgreSQL (SQLite is used by selected isolated tests)
- **AI inference:** TensorFlow/Keras CNN model stored at `models/tee_leaf_model.keras`
- **Authentication:** JWT and OTP workflows; email via SMTP and SMS via Text.lk when configured
- **Uploads:** filesystem storage under `uploads/` (persist this directory in production)

The application modules live in the existing top-level directories. The `app/` package exposes those modules through repository-relative symlinks so existing `app.*` imports and tests resolve consistently. Keep those symlinks when packaging or deploying the source.

## Local development

Use Python 3.12. From the repository root:

```bash
python -m venv .venv
# Windows PowerShell
.venv\Scripts\Activate.ps1
# Linux/macOS
# source .venv/bin/activate

python -m pip install --upgrade pip
pip install -r requirements.txt
```

Create a local `.env` file based on [`.env.example`](.env.example). Set a valid PostgreSQL `DATABASE_URL` and a strong `JWT_SECRET_KEY`.

Run the API:

```bash
uvicorn app.main:app --reload
```

- API root: `http://127.0.0.1:8000/`
- Health check: `http://127.0.0.1:8000/health`
- Swagger UI: `http://127.0.0.1:8000/docs`
- ReDoc: `http://127.0.0.1:8000/redoc`
- OpenAPI JSON: `http://127.0.0.1:8000/openapi.json`

## Environment variables

| Variable | Required | Purpose |
|---|---:|---|
| `DATABASE_URL` | Yes | PostgreSQL connection string |
| `JWT_SECRET_KEY` | Yes | Secret used to sign JWTs; use a long random value |
| `CORS_ORIGINS` | Production | Comma-separated allowed browser origins |
| `UPLOADS_DIR` | No | Upload storage directory; defaults to repository `uploads/` |
| `OTP_DEBUG_LOG` | No | Development-only OTP logging; **must be false in production** |
| `SMTP_HOST`, `SMTP_PORT` | For email OTP | SMTP server configuration |
| `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL` | For email OTP | SMTP credentials and sender |
| `TEXTLK_API_TOKEN`, `TEXTLK_SENDER_ID` | For SMS OTP | Text.lk account credentials |
| `ALERT_RECIPIENT_EMAIL` | No | Optional low-stock alert recipient |

Never commit `.env`, database credentials, SMTP passwords, SMS tokens, or JWT secrets. The `.env.example` file contains placeholders only.

## Docker

The repository-root Dockerfile builds a Python 3.12 image containing the FastAPI application and TensorFlow model.

Build from the backend repository root:

```bash
docker build -t tee-backend .
```

Run the backend container (a reachable PostgreSQL database and environment file are required):

```bash
docker run --rm --env-file .env -p 8000:8000 -v tee-uploads:/app/uploads tee-backend
```

The container exposes port 8000. In the coordinated stack, do not publish this port publicly; the frontend Nginx service reaches it over the private Docker network.

## Coordinated frontend + backend deployment

The `docker-compose.yml` file in this repository describes the two-service demonstration stack:

- `backend`: FastAPI + TensorFlow, with a persistent upload volume
- `frontend`: React/Vite static build served by Nginx
- Nginx proxies `/api/` and `/uploads/` to the backend container
- Only the frontend port is published to the host (default `8080`)

The Compose file expects the frontend repository to be available beside this repository in a directory named `TEE`:

```text
workspace/
├── TEE/             # frontend repository
└── TEE-Backend/     # this backend repository
```

After both working copies are present and the backend `.env` file is configured:

```bash
docker compose up --build -d
docker compose ps
docker compose logs -f backend
```

Open `http://localhost:8080`. Override the host port with `WEB_PORT=80` if port 80 is available.

The database is intentionally **not** provisioned by this Compose file. Use the project's existing PostgreSQL provider or a separately managed PostgreSQL instance. Set `DATABASE_URL` to a host reachable from the Docker container; `localhost` inside a container refers to that container, not your computer.

To stop the stack:

```bash
docker compose down
```

To stop and also remove the named upload volume (this permanently deletes uploaded detection images):

```bash
docker compose down --volumes
```

## Resource considerations

TensorFlow is included in the backend image and the model is loaded into memory by the inference module. A small VPS may be sufficient for a low-traffic demonstration of the non-AI features, but **do not assume a 2 GB RAM VPS can reliably run the full TensorFlow backend and model**. Measure actual idle and inference memory before selecting the production VPS. The SRS's larger server specification remains the project's documented target; this demo deployment should be benchmarked separately.

## Tests

Install the test runner in the development environment:

```bash
pip install pytest
pytest -q
```

Tests use isolated SQLite fixtures where appropriate. A successful test run does not replace a production PostgreSQL integration check or a real image-inference smoke test.

## Security and operations checklist

- Use HTTPS at the public reverse proxy (for example, Nginx + Let's Encrypt).
- Keep PostgreSQL private and use a dedicated least-privilege database user.
- Keep `JWT_SECRET_KEY` and provider credentials outside Git.
- Set `OTP_DEBUG_LOG=false` in production.
- Persist and back up `/app/uploads` if detection images must survive container replacement.
- Restrict inbound VPS firewall access to SSH and the public web ports.
- Review logs without exposing OTPs, tokens, or credentials.
- Run database backups and test restoration before relying on the deployment.

## Related repository

- [TEE Frontend](https://github.com/isururx/TEE)
