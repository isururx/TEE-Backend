# TEE production deployment

This deployment uses the Docker images published to GitHub Container Registry (GHCR).
The PostgreSQL database remains external; this Compose file does not create or migrate a database.

## Files and prerequisites

- Docker Engine with the Compose plugin installed on the VPS.
- A PostgreSQL database reachable from the VPS.
- The two GHCR images:
  - `ghcr.io/isururx/tee-backend:latest`
  - `ghcr.io/isururx/tee-frontend:latest`
- A production `.env` file in the same directory as `docker-compose.prod.yml`.

Keep `.env` out of Git. Restrict its permissions:

```bash
chmod 600 .env
```

Start by copying `.env.example` to `.env`, then set real production values. At minimum configure:

- `DATABASE_URL`: production PostgreSQL connection string. Ensure the database provider allows connections from the VPS and use its required TLS/SSL options.
- `JWT_SECRET_KEY`: a long, unique random secret. Do not reuse the CI or development secret.
- `CORS_ORIGINS`: the exact public frontend origin, for example `https://tee.example.com` once a domain is configured.
- SMTP settings if email OTP is required.
- Text.lk settings if SMS OTP is required.
- `WEB_PORT`: optional; defaults to `8080`.

Do not put application secrets in GitHub Actions secrets or in the Compose file.

## GHCR authentication

If either GHCR package is private, authenticate on the VPS before pulling:

```bash
echo "$GHCR_READ_TOKEN" | docker login ghcr.io -u isururx --password-stdin
```

Use a GitHub personal access token with only the `read:packages` scope. Supply it interactively or through a secure secret manager; do not save it in this repository or in `.env`. If the packages are intentionally made public, this login is not required.

## First deployment

Place `docker-compose.prod.yml`, `.env`, and (optionally) `.env.example` in one deployment directory on the VPS. Then run:

```bash
docker compose -f docker-compose.prod.yml config
docker compose -f docker-compose.prod.yml pull
docker compose -f docker-compose.prod.yml up -d
docker compose -f docker-compose.prod.yml ps
docker compose -f docker-compose.prod.yml logs --tail=100
```

The frontend is exposed on host port `8080` by default. Its Nginx configuration proxies `/api/` and `/uploads/` to the backend over the private Compose network. The backend port is not published directly to the internet.

## Updating after a new main-branch image is published

```bash
docker compose -f docker-compose.prod.yml pull
docker compose -f docker-compose.prod.yml up -d
docker image prune -f
```

The `latest` tags are updated by the GitHub Actions workflows when changes are pushed to `main`. For rollback, use a known-good image SHA tag in the Compose file instead of `latest`.

## Important production follow-ups

1. Configure a domain and HTTPS reverse proxy (Caddy or Nginx) in front of the frontend container. Until then, port `8080` is plain HTTP and should be treated as a temporary validation endpoint.
2. Update `CORS_ORIGINS` to the exact HTTPS origin when the domain is active.
3. Configure PostgreSQL backups and test a restore. The Compose volume `tee-uploads` persists uploaded files, but it is not a backup.
4. Monitor container health and logs after deployment.
5. Confirm that the database schema is at the expected Alembic migration head before serving users. Run migrations using the project's documented migration procedure; do not assume the Compose startup performs migrations.

## Current scope

This file prepares the production containers. It does not yet automate SSH deployment from GitHub Actions because the VPS host, SSH user, SSH key, deployment directory, domain, and HTTPS setup have not been provisioned.
