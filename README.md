# 3R AI Privacy Analyzer (Frontend)

Streamlit web interface for uploading CSV files to the `ai_privacy_analyzer` FastAPI backend and inspecting privacy-isolated results, tables, charts, and an AI-safe handoff prompt.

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
docker build -t 3r-ai-privacy-analyzer-frontend .
```
