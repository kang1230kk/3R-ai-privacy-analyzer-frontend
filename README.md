# 3R AI Privacy Analyzer (Frontend)

Interactive Streamlit dashboard for **blind data cleaning**:

- Reads parameter definitions dynamically from the backend's `GET /schema` endpoint and renders sliders, checkboxes, and numeric bounds automatically.
- Uploads any valid CSV to `POST /predict`, renders a live **SVG Flowchart** of every cleaning step, lets the human inspect **per-step outputs** (`step_summary`), and compares before/after statistics in tables and charts.
- Keeps raw CSV data and cleaning outputs physically isolated from external AI.

## Group Members

- `kang1230kk`
- `chenhuacho`

## Related Repository

- **Backend repo:** https://github.com/kang1230kk/3R-ai-privacy-analyzer-backend

## Configuration

The backend URL is read from the `BACKEND_URL` environment variable (defaulting to `http://127.0.0.1:8000` locally, and `http://backend:8000` inside Docker Compose).

## AI Bridge (`ai_bridge.py`)

The studio's AI assistant and the "open a pull request" button go through a small bridge that runs on the host, not in Docker, because it uses the host's `claude` and `gh` logins. The bridge never receives data rows.

```bash
export AI_BRIDGE_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
python ai_bridge.py
```

Give the frontend the same `AI_BRIDGE_TOKEN` (in Compose, put it in the backend repo's `.env`). The frontend sends it in the `X-Bridge-Token` header.

| Variable | Default | Meaning |
| --- | --- | --- |
| `AI_BRIDGE_TOKEN` | none (required) | Shared secret. The bridge refuses to start without it; every request except `GET /health` needs it, or gets HTTP `401`. |
| `AI_BRIDGE_HOST` | `127.0.0.1` | Listen address. Docker Desktop containers still reach it at `http://host.docker.internal:8090`. Do not use `0.0.0.0`. |
| `AI_BRIDGE_PORT` | `8090` | Listen port. |
| `AI_BRIDGE_ALLOWED_REPOS` | `kang1230kk/3R-ai-privacy-analyzer-backend` | Comma-separated repositories the bridge may open pull requests in. |
| `AI_BRIDGE_URL` (frontend) | `http://host.docker.internal:8090` | Where the frontend finds the bridge. |

`POST /github/pr` takes `{repo, branch, commit_message, files}`, where `files` is the list the backend's `POST /export` returns. It commits all files to a new branch in one commit and opens a pull request with a review checklist; it returns `{pr_url, branch, commit_url}`. It returns HTTP `400` and writes nothing to GitHub when the repository is not allowed, a path is not one of `clean_data.pipeline.json`, `src/ai_privacy_analyzer/dataset.py`, `src/ai_privacy_analyzer/pipeline_steps.py`, or the branch is the default branch or already exists. It never pushes to the default branch.

## Local Testing & Docker Build

```bash
pip install -r requirements-test.txt
pytest
docker build -t 3r-ai-privacy-analyzer-frontend:v2.0.0 .
```
