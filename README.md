# LogScope — DevOps Log Analyzer & CI/CD Dashboard

LogScope is a portfolio-ready Flask project for the skills in the job description: Python development, REST APIs, SQL querying, log analysis, HTML/CSS, testing, Docker, and CI/CD.

## Features

- Authenticated Bootstrap dashboard with Chart.js analytics
- SQLite database accessed safely through SQLAlchemy ORM
- REST endpoint to ingest logs: `POST /logs`
- Import structured `.log` / `.txt` files and view recent events
- Unit tests with pytest, Docker image, and GitHub Actions CI

## Run locally

```bash
cd devops-log-analyzer
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
flask --app app seed
flask --app app run
```

Open `http://127.0.0.1:5000` and sign in with **admin** / **admin123**. Set a unique `SECRET_KEY` before deployment.

## REST API example

```bash
curl -X POST http://127.0.0.1:5000/logs \
  -H 'Content-Type: application/json' \
  -d '{"level":"ERROR","service":"orders","message":"Database timeout"}'
```

The route requires an authenticated session; this makes it a useful demonstration of protected REST API design. For production, use a managed database (such as PostgreSQL) via `DATABASE_URL`, set `SECRET_KEY`, and deploy the Docker image to a container platform. Vercel is not a good fit for a persistent Flask/SQLite service; Render, Railway, or Fly.io are more appropriate.

## CI/CD

`.github/workflows/ci.yml` runs tests and confirms the Docker image builds on every push and pull request. Add your deployment provider's credentials as GitHub repository secrets, then append its deploy action after the build step.
