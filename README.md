# 3R AI Privacy Analyzer (Frontend)

Streamlit frontend for the hospital billing cleaning package. It has two parts:

- **正式清理 (Clean page, default):** upload a hospital billing CSV; the page sends it to the backend's `POST /predict` and shows the result: row counts, a table of billing per department, a bar chart of the totals, and the flowchart of the cleaning steps. When the backend rejects the file or cannot be reached, the page shows the error message. The page only displays results; all cleaning happens in the backend package, so the page, the CLI, and the API give the same answer.
- **資料檢視 / 清理流程圖 (studio):** explore any CSV and design cleaning steps with an AI assistant that never sees the data. These pages call `POST /execute`; the steps they design are committed to the backend package through a pull request before the Clean page uses them.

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
