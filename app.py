# app.py 
import os
from google import genai
from flask import Flask, request, jsonify, render_template
from util_data import suggest_tickers, fetch_price_history, compute_indicators, daily_sentiment_scores
from model_predict import train_predict_model
from dotenv import load_dotenv
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer
import traceback, io, os, requests, math
import pandas as pd
import numpy as np
from pandas.tseries.offsets import BDay
from typing import Any, List, Dict, Optional

load_dotenv()
 

ALPHAVANTAGE_KEY = os.getenv("ALPHAVANTAGE_KEY")
NEWSAPI_KEY = os.getenv("NEWSAPI_KEY")
client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))

app = Flask(__name__, static_folder="static", template_folder="templates")
analyzer = SentimentIntensityAnalyzer()

def trace_to_string() -> str:
    buf = io.StringIO()
    traceback.print_exc(file=buf)
    txt = buf.getvalue()
    lines = txt.strip().splitlines()
    return "\n".join(lines[-12:]) if lines else ""

def normalize_obj(obj: Any) -> Any:
    """Recursively convert numpy types to Python builtins for JSON safety."""
    if isinstance(obj, dict):
        return {k: normalize_obj(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [normalize_obj(x) for x in obj]
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating,)):
        val = float(obj)
        # convert NaN/inf -> None
        if math.isnan(val) or math.isinf(val):
            return None
        return val
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    return obj

@app.route("/")
def home():
    return render_template("index.html")

@app.route("/predict")
def predictor_page():
    return render_template("predictor.html")

@app.route("/compare")
def compare_page():
    return render_template("compare.html")


@app.route("/api/search")
def api_search():
    q = request.args.get("q", "")
    max_sugg = int(request.args.get("max", 8))
    try:
        res = suggest_tickers(q, max_suggestions=max_sugg)
        if res is None:
            res = []
        return jsonify(res)
    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": "search_failed", "message": str(e), "trace": trace_to_string()}), 500

@app.route("/api/history/<symbol>")
def api_history(symbol: str):
    # returns history array of rows {date, Open, High, Low, Close, Volume, ...indicators}
    period = request.args.get("period", "1y")
    interval = request.args.get("interval", "1d")
    try:
        df = fetch_price_history(symbol, period=period, interval=interval)
        if df is None or not isinstance(df, pd.DataFrame) or df.empty:
            return jsonify({"error": "no_data", "symbol": symbol}), 400

        ind = compute_indicators(df)
        if ind is None or not isinstance(ind, pd.DataFrame) or ind.empty:
            return jsonify({"error": "indicators_failed", "symbol": symbol}), 400

        # ensure 'date' column exists and is iso-formatted
        if "date" not in ind.columns:
            ind = ind.reset_index().rename(columns={ind.columns[0]: "date"})
        try:
            ind["date"] = pd.to_datetime(ind["date"]).dt.strftime("%Y-%m-%dT%H:%M:%S")
        except Exception:
            ind["date"] = ind["date"].astype(str)

        # replace NaN and convert numpy types
        ind = ind.replace({np.nan: None})

        records = ind.to_dict(orient="records") if isinstance(ind, pd.DataFrame) else []
        records = [normalize_obj(r) for r in records]
        return jsonify({"symbol": symbol, "history": records})
    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": "Failed to fetch/process history", "message": str(e), "trace": trace_to_string()}), 400

@app.route("/api/predict/<symbol>")
def api_predict_single(symbol: str):
    """
    Single-step predict endpoint. Trains model on recent history and predicts the next close.
    Returns { prediction, confidence (0-100), r2 } or structured error.
    """
    try:
        # fetch 2y daily for training stability
        df = fetch_price_history(symbol, period="2y", interval="1d")
        if df is None or df.empty:
            return jsonify({"error": "no_history", "symbol": symbol}), 400

        df_ind = compute_indicators(df)
        if df_ind is None or df_ind.empty:
            return jsonify({"error": "indicator_failure"}), 400

        # ensure date column
        if "date" not in df_ind.columns:
            df_ind = df_ind.reset_index().rename(columns={df_ind.columns[0]: "date"})
        # use the helper train_predict_model with horizon=1
        result = train_predict_model(df_ind, n_lags=10, horizon=1)
        # The train_predict_model returns either (dict, model, feature_cols) when horizon==1 (in our adapted implementation),
        # or dict when horizon>1. We'll handle both shapes.
        if isinstance(result, tuple) and len(result) == 3:
            res_dict, model, feature_cols = result
            res = res_dict
        elif isinstance(result, dict):
            # either error or already-predicted
            if "error" in result:
                return jsonify({"error": "model_error", "detail": result.get("error")}), 400
            # transform to expected shape
            return jsonify(normalize_obj(result))
        else:
            return jsonify({"error": "unexpected_model_result"}), 500

        return jsonify(normalize_obj(res))
    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": "prediction_failed", "message": str(e), "trace": trace_to_string()}), 400

@app.route("/api/predict_horizon/<symbol>")
def api_predict_horizon(symbol: str):
    """
    Predict 1..7 business days ahead and return for each predicted day:
      { date, predicted_close, open, high, low, volume }
    This function trains model and rolls forward n steps.
    """
    try:
        try:
            days = int(request.args.get("days", 7))
        except Exception:
            return jsonify({"error":"invalid_days_param"}), 400
        if days < 1 or days > 30:
            return jsonify({"error":"days must be between 1 and 30"}), 400

        df = fetch_price_history(symbol, period="2y", interval="1d")
        if df is None or df.empty:
            return jsonify({"error":"no_history_for_symbol", "symbol": symbol}), 400

        df_ind = compute_indicators(df)
        if df_ind is None or df_ind.empty:
            return jsonify({"error":"failed_computing_indicators", "symbol": symbol}), 400

        if "date" not in df_ind.columns:
            df_ind = df_ind.reset_index().rename(columns={df_ind.columns[0]: "date"})
        df_ind = df_ind.sort_values("date").reset_index(drop=True)

        # compute recent volatility and avg volume
        df_ind["ret"] = pd.to_numeric(df_ind["Close"], errors="coerce").pct_change()
        recent_std = df_ind["ret"].rolling(10).std().dropna()
        vol_est = float(recent_std.iloc[-1]) if len(recent_std) else 0.01
        avg_volume = None
        if "Volume" in df_ind.columns:
            try:
                avg_volume = float(pd.to_numeric(df_ind["Volume"], errors="coerce").rolling(10).mean().iloc[-1])
            except Exception:
                avg_volume = None

        train_result = train_predict_model(df_ind, n_lags=10, horizon=days)
        # If train_predict_model returns an error dict:
        if isinstance(train_result, dict) and "error" in train_result:
            return jsonify({"error":"model_error","detail": train_result.get("error")}), 400

        # train_predict_model in our code returns dict for multi-horizon case
        if isinstance(train_result, dict) and "predicted" in train_result:
            preds_list = train_result.get("predicted", [])
            # convert to desired structure (include OHLCV estimation)
            last_row = df_ind.iloc[-1]
            try:
                last_date = pd.to_datetime(last_row["date"])
            except Exception:
                last_date = pd.Timestamp.utcnow()
            closes = list(pd.to_numeric(df_ind["Close"], errors="coerce").dropna().values[-10:])
            last_close = float(last_row["Close"]) if pd.notnull(last_row["Close"]) else (closes[-1] if closes else 0.0)

            preds_out = []
            # preds_list elements may have just close values or dicts with 'close'
            for i, pitem in enumerate(preds_list):
                pval = float(pitem.get("close")) if isinstance(pitem, dict) and "close" in pitem else float(pitem)
                # next business day
                next_date = last_date + BDay(i+1)
                high = max(pval, closes[-1]) * (1 + vol_est)
                low = min(pval, closes[-1]) * (1 - vol_est)
                open_price = float(closes[-1])
                volume_est = float(avg_volume) if avg_volume is not None else None
                preds_out.append({
                    "date": next_date.strftime("%Y-%m-%dT%H:%M:%S"),
                    "predicted_close": float(pval),
                    "open": open_price,
                    "high": float(high),
                    "low": float(low),
                    "volume": volume_est
                })
                closes.append(float(pval))
            # include r2/confidence if provided
            conf = train_result.get("confidence") if isinstance(train_result, dict) else None
            r2 = train_result.get("r2") if isinstance(train_result, dict) else None

            return jsonify(normalize_obj({
                "symbol": symbol,
                "last_close": last_close,
                "predictions": preds_out,
                "confidence": conf,
                "r2": r2
            }))
        else:
            # Unexpected return shape -> fallback to earlier approach
            # Try training again with horizon param to get (result, model, feature_cols)
            rr = train_predict_model(df_ind, n_lags=10, horizon=days)
            if isinstance(rr, tuple) and len(rr) == 3:
                res_dict, model, feature_cols = rr
                # res_dict may contain "predicted" list with dates - normalize and return
                return jsonify(normalize_obj(res_dict))
            return jsonify({"error":"unexpected_model_output"}), 500

    except Exception as e:
        traceback.print_exc()
        return jsonify({"error":"Failed to predict horizon","message":str(e),"trace":trace_to_string()}), 400

@app.route("/api/compare")
def api_compare():
    """
    Compare two tickers over a given period.
    Returns JSON:
      { left: { summary: {start, end, pct_change} }, right: { summary: {...} } }
    Always returns JSON (errors use structured JSON).
    """
    left = (request.args.get("left") or "").strip().upper()
    right = (request.args.get("right") or "").strip().upper()
    period = request.args.get("period", "6mo")

    if not left or not right:
        return jsonify({"error": "left and right symbols are required"}), 400

    def safe_fetch_summary(symbol: str) -> Optional[Dict[str, Any]]:
        try:
            df = fetch_price_history(symbol, period=period, interval="1d")
            if df is None or df.empty:
                return None
            # safe numeric closes
            closes = pd.to_numeric(df["Close"], errors="coerce").dropna()
            if closes.empty:
                return None
            start = float(closes.iloc[0])
            end = float(closes.iloc[-1])
            pct = ((end - start) / start * 100.0) if start != 0 else None
            return {"start": start, "end": end, "pct_change": pct}
        except Exception as e:
            # log server side and return None to caller
            traceback.print_exc()
            return None

    left_summary = safe_fetch_summary(left)
    right_summary = safe_fetch_summary(right)

    if left_summary is None or right_summary is None:
        return jsonify({
            "error": "compare_failed",
            "detail": "Could not fetch data for one or both tickers",
            "left_valid": left_summary is not None,
            "right_valid": right_summary is not None
        }), 400

    return jsonify(normalize_obj({
        "left": {"summary": left_summary},
        "right": {"summary": right_summary}
    }))

@app.route("/api/extras/<symbol>")
def api_extras(symbol: str):
    """
    Fetch extra info: e.g., news for a ticker. This endpoint will always return JSON;
    if NEWSAPI_KEY is missing or the API call fails we return empty list and helpful message.
    """
    try:
        symbol = symbol.strip().upper()
        if not symbol:
            return jsonify({"error": "symbol required"}), 400

        # if no key, fallback to empty list with message (frontend should handle gracefully)
        if not NEWSAPI_KEY:
            return jsonify({"news": [], "note": "NEWSAPI_KEY not configured"}), 200

        # Use NewsAPI to search for company news (this is a simple approach; you can improve the query)
        q = f"{symbol} stock OR {symbol} share OR {symbol} company"
        url = "https://newsapi.org/v2/everything"
        params = {"q": q, "pageSize": 10, "sortBy": "publishedAt", "language": "en", "apiKey": NEWSAPI_KEY}
        try:
            resp = requests.get(url, params=params, timeout=8)
            if resp.status_code != 200:
                # return empty news with hint
                return jsonify({"news": [], "note": f"newsapi returned {resp.status_code}"}), 200
            js = resp.json()
            articles = js.get("articles", [])
            # Normalize to minimal fields used by frontend
            out = []
            for a in articles:
                out.append({
                    "title": a.get("title"),
                    "description": a.get("description"),
                    "url": a.get("url"),
                    "source": a.get("source", {}).get("name"),
                    "publishedAt": a.get("publishedAt")
                })
            return jsonify({"news": out})
        except Exception:
            traceback.print_exc()
            return jsonify({"news": [], "note": "news_fetch_error"}), 200

    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": "extras_failed", "message": str(e), "trace": trace_to_string()}), 400
# AI AGENT
@app.route("/ai/chat", methods=["POST"])
def ai_chat():
    try:
        data = request.get_json(force=True)
        question = (data.get("question") or "").strip()
        level = data.get("level", "Beginner")

        if not question:
            return jsonify({"answer": "Please enter a stock-related question."})

        system_prompt = f"""
You are a Stock Education AI.

Domain:
Stocks, investing concepts, trading concepts, financial markets, and economics.

Scope Control:
- ONLY answer questions related to the above domain.
- If a question is outside this scope, politely refuse.

Strict Rules:
- Do NOT give financial advice.
- Do NOT recommend specific stocks or assets.
- Do NOT predict prices or returns.
- Education only.

Response Formatting:
- DO NOT use markdown.
- DO NOT use symbols like *, **, ###, -, or bullet points.
- Use plain text only.
- Use short paragraphs or numbered sentences if needed.

Response Length:
- Be concise by default.
- Answer in the shortest clear way possible.
- Do NOT go into detail unless the user explicitly asks for it.
- If detail is needed, expand only on the specific part asked.

Teaching Level: {level}

Adjust explanations strictly based on level:
Beginner: very simple language, no jargon, simple examples.
Intermediate: explain indicators, ratios, and logic.
Advanced: technical explanations, formulas, and deeper reasoning.

If asked for advice or recommendations:
- Refuse politely.
- Offer an educational explanation instead.

Tone:
Neutral, clear, and factual.

Goal:
Help the user understand stocks and markets without influencing decisions.


"""

        response = client.models.generate_content(
            model="models/gemini-flash-latest",
            contents=system_prompt + "\nQuestion: " + question
        )

        return jsonify({"answer": response.text})

    except Exception as e:
        traceback.print_exc()

        msg = str(e)

        if "429" in msg or "RESOURCE_EXHAUSTED" in msg:
            return jsonify({
                "answer": "⏳ AI rate limit reached. Please wait 1 minute and try again."
        })

        return jsonify({
            "answer": "⚠️ AI service error. Please try again shortly."
        })



@app.route("/ai")
def ai_page():
    return render_template("ai.html")



# Catch-all to return JSON for missing API routes (helps debugging from frontend)
@app.errorhandler(404)
def handle_404(err):
    # If request path starts with /api/ return JSON; else show HTML page (normal behavior)
    if request.path.startswith("/api/"):
        return jsonify({"error": "not_found", "path": request.path}), 404
    # for non-API routes, let Flask render default 404 page
    return render_template("404.html"), 404

if __name__ == "__main__":
    import os
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)

