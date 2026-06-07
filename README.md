# marketlens-frontend

![Python 3.11](https://img.shields.io/badge/python-3.11-blue.svg)
![Flask](https://img.shields.io/badge/flask-%23000.svg?logo=flask&logoColor=white)
![MIT License](https://img.shields.io/badge/license-MIT-green.svg)
![Docker](https://img.shields.io/badge/docker-%230db7ed.svg?logo=docker&logoColor=white)

Real-time BI dashboard built with Flask and Plotly. Displays KPIs, PCA projections, K-Means cluster maps, pricing distributions, and a LangChain conversational AI assistant over enriched product data. Data is pulled statelessly from MinIO via environment-configured URLs.

## Quick Start

1. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
2. Set up your environment variables (see `.env.example`).
3. Run the application:
   ```bash
   python app.py
   ```

## Environment Variables

- `DEEPSEEK_API_KEY`: API key for the DeepSeek LLM.
- `DATA_URL`: URL to fetch the enriched product data JSON.
- `FLASK_ENV`: Set to `production` or `development`.

## Docker Usage

Build the image:
```bash
docker build -t marketlens-frontend .
```

Run the container:
```bash
docker run -p 5000:5000 --env-file .env marketlens-frontend
```

## Part of the MarketLens AI Platform

This frontend is a decoupled component of the MarketLens AI Pipeline MLOps Architecture. It consumes processed artifacts to provide actionable insights for eCommerce intelligence.

---
**Author:** Yassine Kamouss — FST Tanger, LSI 2, 2025/2026
