"""Flask backend for Smart eCommerce Intelligence Dashboard."""

import json
import os
from typing import Any, Dict, List, Optional

import pandas as pd
import requests
import boto3
import time
from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST
from flask import Flask, jsonify, render_template, request, Response
from langchain_deepseek import ChatDeepSeek
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)

# Prometheus Metrics
REQUEST_COUNT = Counter(
    'marketlens_frontend_requests_total', 
    'Total HTTP Requests', 
    ['method', 'endpoint', 'http_status']
)
REQUEST_LATENCY = Histogram(
    'marketlens_frontend_request_latency_seconds', 
    'HTTP Request Latency', 
    ['method', 'endpoint']
)

@app.before_request
def start_timer():
    request.start_time = time.time()

@app.after_request
def log_request(response):
    if hasattr(request, 'start_time'):
        latency = time.time() - request.start_time
        REQUEST_LATENCY.labels(method=request.method, endpoint=request.path).observe(latency)
        REQUEST_COUNT.labels(method=request.method, endpoint=request.path, http_status=response.status_code).inc()
    return response

@app.route("/metrics")
def metrics():
    return Response(generate_latest(), mimetype=CONTENT_TYPE_LATEST)

S3_BUCKET = os.environ.get("S3_BUCKET", "marketlens-raw-ingestion-v110")
DATA_KEY = os.environ.get("DATA_KEY", "top_k_products.json")

def load_data() -> pd.DataFrame:
    try:
        s3 = boto3.client("s3")
        response = s3.get_object(Bucket=S3_BUCKET, Key=DATA_KEY)
        data = json.loads(response["Body"].read().decode("utf-8"))
        df = pd.DataFrame(data)
    except Exception as e:
        print(f"Error fetching data from S3 {S3_BUCKET}/{DATA_KEY}: {e}")
        return pd.DataFrame()

    if df.empty:
        return df

    numeric_columns = ["price", "promotional_price", "rating", "review_count", "final_score", "pca_1", "pca_2"]
    for col in numeric_columns:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    if "cluster_id" in df.columns:
        df["cluster_id"] = pd.to_numeric(df["cluster_id"], errors="coerce").astype("Int64")
    return df

def apply_filters(df: pd.DataFrame, filters: dict) -> pd.DataFrame:
    filtered_df = df.copy()
    categories = filters.get("categories", [])
    stock_status = filters.get("stock_status", [])
    
    # Robust column matching: check for standardized_category OR category
    category_col = "standardized_category" if "standardized_category" in df.columns else "category"
    if categories and category_col in df.columns:
        filtered_df = filtered_df[filtered_df[category_col].astype(str).isin(categories)]
    
    if stock_status and "stock_status" in df.columns:
        filtered_df = filtered_df[filtered_df["stock_status"].astype(str).isin(stock_status)]
        
    return filtered_df

def get_unique_values(df: pd.DataFrame, column: str) -> List[str]:
    if column not in df.columns:
        return []
    return sorted(df[column].dropna().astype(str).unique().tolist())

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/api/data", methods=["POST"])
def get_dashboard_data():
    filters = request.json or {}
    df = load_data()
    if df.empty:
        return jsonify({"error": "No data available"}), 404
        
    # Get options for filters before filtering
    category_col = "standardized_category" if "standardized_category" in df.columns else "category"
    filter_options = {
        "categories": get_unique_values(df, category_col),
        "stock_status": get_unique_values(df, "stock_status")
    }

    filtered_df = apply_filters(df, filters)
    
    # KPIs
    kpis = {
        "total_products": len(filtered_df),
        "avg_price": float(filtered_df["price"].mean()) if not filtered_df["price"].empty and not pd.isna(filtered_df["price"].mean()) else 0.0,
        "avg_score": float(filtered_df["final_score"].mean()) if not filtered_df["final_score"].empty and not pd.isna(filtered_df["final_score"].mean()) else 0.0,
    }

    # Association rules (In a stateless environment, these might also come from a URL or be embedded)
    rules = []
    # For now, keeping it simple as association rules are secondary to the main products data
    # In a full production setup, RULES_URL would be used similarly to DATA_URL

    # Clean data for frontend table and charts
    display_df = filtered_df.copy()
    display_df = display_df.fillna("N/A")
    # convert nested dicts/lists to string
    for col in display_df.columns:
        if display_df[col].apply(lambda x: isinstance(x, (dict, list))).any():
            display_df = display_df.drop(columns=[col])
            
    records = display_df.to_dict(orient="records")

    return jsonify({
        "kpis": kpis,
        "filter_options": filter_options,
        "data": records,
        "association_rules": rules
    })

@app.route("/api/chat", methods=["POST"])
def chat():
    data = request.json or {}
    user_message = data.get("message", "")
    filters = data.get("filters", {})
    history = data.get("history", [])
    
    if not user_message:
        return jsonify({"error": "Message is required"}), 400
        
    df = load_data()
    filtered_df = apply_filters(df, filters)
    
    deepseek_api_key = os.environ.get("DEEPSEEK_API_KEY")
    if not deepseek_api_key:
        return jsonify({"reply": "Error: DEEPSEEK_API_KEY is not set in environment."})

    try:
        llm = ChatDeepSeek(
            model="deepseek-chat",
            temperature=0.2,
            max_retries=3
        )
        
        # Build context
        safe_df = filtered_df.copy()
        for col in safe_df.columns:
            safe_df[col] = safe_df[col].apply(lambda x: str(x) if isinstance(x, (dict, list)) else x)
        
        data_summary = json.dumps(safe_df.head(100).to_dict(orient="records"), ensure_ascii=False)
        history_context = "\n".join([f"{msg['role'].capitalize()}: {msg['content']}" for msg in history[-6:]])
        
        prompt = (
            "You are a helpful eCommerce BI assistant. "
            "Answer the user's question based ONLY on the following dataset of top products: "
            f"{data_summary}\n\n"
            "Keep answers concise, factual, and reference only visible data. "
            "If the answer is not in the data, say you cannot find it in the filtered dataset.\n\n"
            f"Conversation context:\n{history_context}\n\n"
            f"User question: {user_message}"
        )
        
        response = llm.invoke(prompt)
        reply = response.content if hasattr(response, "content") else str(response)
        
        return jsonify({"reply": reply})
    except Exception as e:
        return jsonify({"reply": f"AI service error: {str(e)}"})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
