# train_hybrid_model.py
import os, argparse, joblib
import numpy as np, pandas as pd, yfinance as yf
from datetime import timedelta
from sklearn.model_selection import TimeSeriesSplit
from sklearn.metrics import accuracy_score, roc_auc_score
from sklearn.preprocessing import StandardScaler
from sklearn.ensemble import RandomForestClassifier

# Attempt to import daily sentiment helper from util_data; if not present, define a fallback
try:
    from util_data import daily_sentiment_scores
except Exception:
    def daily_sentiment_scores(ticker, dates):
        idx = pd.DatetimeIndex(dates)
        return pd.Series(0.0, index=idx)

MODEL_DIR = "models"
os.makedirs(MODEL_DIR, exist_ok=True)

def add_technical_indicators(df):
    df = df.copy()
    df["return_1"] = df["Close"].pct_change(1)
    df["return_3"] = df["Close"].pct_change(3)
    df["volatility_5"] = df["Close"].pct_change().rolling(5).std()
    df["sma_5"] = df["Close"].rolling(5).mean()
    df["sma_10"] = df["Close"].rolling(10).mean()
    df["ema_12"] = df["Close"].ewm(span=12, adjust=False).mean()
    df["ema_26"] = df["Close"].ewm(span=26, adjust=False).mean()
    df["macd"] = df["ema_12"] - df["ema_26"]
    delta = df["Close"].diff()
    up = delta.clip(lower=0)
    down = -1 * delta.clip(upper=0)
    roll_up = up.rolling(14).mean()
    roll_down = down.rolling(14).mean()
    rs = roll_up / (roll_down + 1e-8)
    df["rsi_14"] = 100 - (100 / (1 + rs))
    df["bb_mid"] = df["Close"].rolling(20).mean()
    df["bb_std"] = df["Close"].rolling(20).std()
    df = df.fillna(method="ffill").fillna(0)
    return df

def prepare_dataset(ticker, years=3):
    end = pd.Timestamp.utcnow().normalize()
    start = end - pd.Timedelta(days=365 * years)
    df = yf.Ticker(ticker).history(start=start.strftime("%Y-%m-%d"), end=end.strftime("%Y-%m-%d"))
    if df is None or df.empty:
        raise ValueError("No data for ticker " + ticker)
    df = df[["Open","High","Low","Close","Volume"]].copy()
    df.index = pd.to_datetime(df.index)
    df = add_technical_indicators(df)
    # get daily sentiment scores (series aligned to df.index)
    sentiment = daily_sentiment_scores(ticker, df.index)
    # ensure same length and index alignment
    if not isinstance(sentiment, pd.Series):
        sentiment = pd.Series(sentiment, index=df.index)
    sentiment = sentiment.reindex(df.index).fillna(0.0)
    df["sentiment"] = sentiment.values
    df["next_close"] = df["Close"].shift(-1)
    df["target"] = (df["next_close"] > df["Close"]).astype(int)
    df = df.dropna(subset=["target"])
    return df

def train(ticker="AAPL", years=3, out_path=None):
    df = prepare_dataset(ticker, years=years)
    feature_cols = ["return_1","return_3","volatility_5","sma_5","sma_10","ema_12","ema_26","macd","rsi_14","bb_mid","bb_std","sentiment","Volume"]
    X = df[feature_cols].astype(float).fillna(0)
    y = df["target"].astype(int)
    tscv = TimeSeriesSplit(n_splits=5)
    accs, rocs = [], []
    for train_idx, test_idx in tscv.split(X):
        Xtr, Xte = X.iloc[train_idx], X.iloc[test_idx]
        ytr, yte = y.iloc[train_idx], y.iloc[test_idx]
        scaler = StandardScaler()
        Xtr_s = scaler.fit_transform(Xtr)
        Xte_s = scaler.transform(Xte)
        model = RandomForestClassifier(n_estimators=150, random_state=0, n_jobs=-1)
        model.fit(Xtr_s, ytr)
        preds = model.predict(Xte_s)
        probs = model.predict_proba(Xte_s)[:,1]
        acc = accuracy_score(yte, preds)
        try:
            roc = roc_auc_score(yte, probs)
        except Exception:
            roc = float("nan")
        accs.append(acc); rocs.append(roc)
        print(f"fold acc: {acc:.4f} roc: {roc:.4f}")
    print(f"[+] CV acc mean: {np.mean(accs):.4f} ± {np.std(accs):.4f}")
    final_scaler = StandardScaler()
    X_full_s = final_scaler.fit_transform(X)
    final_model = RandomForestClassifier(n_estimators=300, random_state=0, n_jobs=-1)
    final_model.fit(X_full_s, y)
    if out_path is None:
        out_path = os.path.join(MODEL_DIR, f"hybrid_model_{ticker}.pkl")
    payload = {"model": final_model, "scaler": final_scaler, "features": feature_cols, "ticker": ticker}
    joblib.dump(payload, out_path)
    print(f"[+] Saved model to {out_path}")
    return out_path

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--ticker", default="AAPL")
    parser.add_argument("--years", type=int, default=3)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()
    out = args.out or os.path.join(MODEL_DIR, f"hybrid_model_{args.ticker}.pkl")
    train(args.ticker, years=args.years, out_path=out)
