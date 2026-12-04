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

## Local Testing & Docker Build

```bash
pip install -r requirements-test.txt
pytest
docker build -t 3r-ai-privacy-analyzer-frontend:v2.0.0 .
```
