# 3R AI Privacy Analyzer (Frontend)

Streamlit frontend for the hospital billing cleaning package. It has two parts:

- **正式清理 (Clean page, default):** before any upload, the page shows the cleaning steps (title, description, and code of each) from the backend's `GET /schema`. Upload a hospital billing CSV; the page sends it to `POST /predict` and shows the result: row counts, a table of billing per department, a bar chart of the totals, and the flowchart with the rows each step removed. A **下載清理後的資料（CSV）** button downloads the cleaned rows from `POST /clean-csv` (`<name>_cleaned.csv`). When the backend rejects the file or cannot be reached, the page shows the error message. The page only displays results; all cleaning happens in the backend package, so the page, the CLI, and the API give the same answer. The steps before upload and the download need a backend with `pipeline_steps` and `/clean-csv` (after `v0.4.0`); with an older backend the page says so and the rest still works.
- **資料檢視 / 清理流程圖 (studio):** explore any CSV and design cleaning steps with an AI assistant that never sees the data. These pages call `POST /execute`; the steps they design are committed to the backend package through a pull request before the Clean page uses them.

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
| `AI_BRIDGE_HOST` | `127.0.0.1` | Listen address. Docker Desktop containers still reach it at `http://host.docker.internal:8090`. On Linux with Docker Engine (no Docker Desktop), containers cannot reach `127.0.0.1` on the host: set it to the `docker0` address that `host.docker.internal` points to (usually `172.17.0.1`; see `ip -4 addr show docker0`). Do not use `0.0.0.0`. |
| `AI_BRIDGE_PORT` | `8090` | Listen port. |
| `AI_BRIDGE_ALLOWED_REPOS` | `kang1230kk/3R-ai-privacy-analyzer-backend` | Comma-separated repositories the bridge may open pull requests in. |
| `AI_BRIDGE_URL` (frontend) | `http://host.docker.internal:8090` | Where the frontend finds the bridge. |
| `PIPELINE_REPO` (frontend) | `kang1230kk/3R-ai-privacy-analyzer-backend` | Repository the studio proposes finalised pipelines to. It must also be in `AI_BRIDGE_ALLOWED_REPOS`. |

`POST /github/pr` takes `{repo, branch, commit_message, files}`, where `files` is the list the backend's `POST /export` returns. It commits all files to a new branch in one commit and opens a pull request with a review checklist; it returns `{pr_url, branch, commit_url}`. It returns HTTP `400` and writes nothing to GitHub when the repository is not allowed, a path is not one of `clean_data.pipeline.json`, `src/ai_privacy_analyzer/dataset.py`, `src/ai_privacy_analyzer/pipeline_steps.py`, or the branch is the default branch or already exists. It never pushes to the default branch.

## Finalising a pipeline (定稿並開 PR)

When the steps in the studio are ready, click **定稿並開 PR** on the 清理流程圖 page:

1. Choose the group column and the value column for the result table, and a branch name (not `main`).
2. **預覽產生的程式碼** sends the CSV, steps, and columns to the backend's `POST /export`. The backend runs the steps on the CSV; if one fails, the dialog shows the error. Otherwise it shows the three generated files: `clean_data.pipeline.json`, `dataset.py`, and `pipeline_steps.py`.
3. **開 PR** sends those files, unchanged, to the bridge's `POST /github/pr`, which opens a pull request in `PIPELINE_REPO`. No data rows are sent.
4. A teammate reviews the pull request and CI checks it. After it is merged, run `git pull` and `docker compose up --build` in the backend repo; the 正式清理 page then uses the new steps.

## Local Testing & Docker Build

```bash
pip install -r requirements-test.txt
pytest
docker build -t 3r-ai-privacy-analyzer-frontend .
```

CI runs `pytest` and `docker build` on every push and pull request. On a `v*` tag, after both pass, the `docker-release` job publishes the image to Docker Hub as `st112024801/ai_privacy_analyzer_frontend:<version>` and `:latest` (for example, tag `v6.1.1` → `6.1.1`). The backend's `compose.yaml` runs this image. The job needs the repository secrets `DOCKERHUB_USERNAME` and `DOCKERHUB_TOKEN`.
