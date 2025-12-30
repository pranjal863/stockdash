# model_predict.py
import pandas as pd
import numpy as np
from sklearn.ensemble import RandomForestRegressor
from sklearn.model_selection import TimeSeriesSplit
from sklearn.metrics import r2_score, mean_squared_error
from datetime import datetime, timedelta

def prepare_features(df, n_lags=10):
    """
    Expects df with 'date' column (datetime-like) and 'Close'
    Returns X, y, df2 (prepared), feature_cols
    """
    df2 = df.copy()
    if 'date' in df2.columns:
        df2['date'] = pd.to_datetime(df2['date'])
    else:
        df2 = df2.reset_index()
        if 'date' in df2.columns:
            df2['date'] = pd.to_datetime(df2['date'])
    df2 = df2.sort_values("date").reset_index(drop=True)

    df2['Close'] = pd.to_numeric(df2['Close'], errors='coerce')
    for lag in range(1, n_lags+1):
        df2[f'close_lag_{lag}'] = df2['Close'].shift(lag)
    df2 = df2.fillna(method='ffill').fillna(0)
    df2['target'] = df2['Close'].shift(-1)
    df2 = df2.dropna(subset=['target']).reset_index(drop=True)
    feature_cols = [c for c in df2.columns if c.startswith('close_lag_')]
    X = df2[feature_cols].copy()
    y = df2['target'].copy()
    return X, y, df2, feature_cols

def iterative_predict(model, last_row_features, n_steps, feature_cols):
    preds = []
    lags = [float(last_row_features.get(c, 0.0)) for c in feature_cols]
    for step in range(n_steps):
        X_row = np.array([lags]).astype(float)
        p = model.predict(X_row)[0]
        preds.append(float(p))
        lags = [p] + lags[:-1]
    return preds

def train_predict_model(df, n_lags=10, horizon=1):
    """
    Trains a RandomForest on lag features and returns:
      if horizon == 1 -> (result_dict, model, feature_cols)
      else -> dict with predicted list etc.
    """
    try:
        X, y, df2, feature_cols = prepare_features(df, n_lags=n_lags)
    except Exception as e:
        return {"error": f"prepare_features failed: {e}"}

    if len(X) < 50:
        return {"error": "not enough historical data"}

    tscv = TimeSeriesSplit(n_splits=3)
    r2s = []
    for train_idx, test_idx in tscv.split(X):
        Xtr, Xte = X.iloc[train_idx], X.iloc[test_idx]
        ytr, yte = y.iloc[train_idx], y.iloc[test_idx]
        m = RandomForestRegressor(n_estimators=100, random_state=42)
        m.fit(Xtr, ytr)
        yp = m.predict(Xte)
        try:
            r2s.append(r2_score(yte, yp))
        except:
            r2s.append(0.0)
    mean_r2 = float(np.nanmean(r2s)) if r2s else 0.0

    final_model = RandomForestRegressor(n_estimators=200, random_state=42)
    final_model.fit(X, y)

    last_row = df2.iloc[-1]
    last_close = float(last_row['Close'])
    # predict next 1..horizon steps
    preds = iterative_predict(final_model, last_row, horizon, feature_cols)

    if horizon == 1:
        pred = float(preds[0])
        # confidence derived from mean R^2 (clamped)
        mean_r2_clamped = max(min(mean_r2, 1.0), -1.0)
        conf = (mean_r2_clamped + 0.5) / 1.5
        conf_score = float(max(0, min(1, conf)) * 100)
        return {"prediction": float(pred), "confidence": conf_score, "r2": float(mean_r2_clamped)}, final_model, feature_cols

    # else build list with dates (skip weekends)
    future = []
    d = pd.to_datetime(last_row['date'])
    added = 0
    while added < horizon:
        d = d + timedelta(days=1)
        if d.weekday() >= 5:
            continue
        future.append(d)
        added += 1

    predicted = []
    for dt, p in zip(future, preds):
        predicted.append({"date": dt.strftime('%Y-%m-%dT%H:%M:%S'), "close": float(p)})

    dir_label = 'neutral'
    if preds:
        if preds[-1] > last_close: dir_label = 'up'
        elif preds[-1] < last_close: dir_label = 'down'

    return {"predicted": predicted, "r2": mean_r2, "direction": dir_label, "last_close": last_close}
