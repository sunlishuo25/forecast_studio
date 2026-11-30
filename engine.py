from functools import lru_cache
from pathlib import Path
from threading import Lock
import os
import json
import numpy as np
import pandas as pd
from schema import Task, Settings

ROOT = Path(__file__).resolve().parent
LOCK = Lock()


def numeric(series, strip=False):
    if strip:
        series = series.astype("string").str.replace(",", "", regex=False).str.extract(
            r"^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*[^\d.]*$", expand=False)
    return pd.to_numeric(series, errors="coerce").replace([np.inf, -np.inf], np.nan)


def prepare(frame, task, horizon, skipped=None, origin=None):
    task.check(frame.columns)
    values = task.target_cols + task.past_covariates + task.known_future_covariates
    aliases = {name: f"v{i}" for i, name in enumerate(values)}
    source = frame[values].rename(columns=aliases).copy()
    source["timestamp"] = pd.to_datetime(frame[task.time_col], errors="raise", format="mixed")
    if isinstance(task.id_col, list):
        ids = frame[task.id_col].astype("string")
        if ids.isna().any().any() or not task.id_col:
            raise ValueError("复合分组字段须完整")
        source["item_id"] = [json.dumps(row, ensure_ascii=False) for row in ids.itertuples(index=False, name=None)]
    else:
        source["item_id"] = frame[task.id_col].astype("string") if task.id_col else "全部"
    if source[["timestamp", "item_id"]].isna().any().any() or source.duplicated(["timestamp","item_id"]).any():
        raise ValueError("时间和序列标识须完整，同一序列时间不得重复")
    targets = [aliases[c] for c in task.target_cols]
    known = [aliases[c] for c in task.known_future_covariates]
    contexts, futures, audit = [], [], []
    def skip(key, periods, counts, reason):
        if skipped is None:
            raise ValueError(f"{key} {reason}")
        labels = task.id_col if isinstance(task.id_col, list) else ([task.id_col] if task.id_col else [])
        keys = json.loads(key) if isinstance(task.id_col, list) else [str(key)]
        skipped.append(dict(series=str(key), groups=dict(zip(labels,keys)), history_steps=int(periods),
                            observations=counts, reason=reason))

    for key, group in source.groupby("item_id", sort=True):
        group = group.drop(columns="item_id").set_index("timestamp").sort_index()
        observed = group[targets].notna().any(axis=1)
        if not observed.any():
            skip(key,0,{name:0 for name in task.target_cols},"无历史目标")
            continue
        cutoff = origin if origin is not None else group.index[observed][-1]
        start = group.index[0]
        if ((group.index - start) % task.step != pd.Timedelta(0)).any():
            raise ValueError(f"{key} 的时间戳与任务粒度不对齐")
        periods = (cutoff-start)//task.step + 1
        if periods > 2_000_000:
            raise ValueError("补齐时间轴后单序列超过两百万步，请检查粒度")
        history_index = pd.date_range(start, periods=periods, freq=task.step)
        future_index = pd.date_range(cutoff+task.step, periods=horizon, freq=task.step)
        hist = group.reindex(history_index)
        future = group.reindex(future_index)[known].copy()
        changed = {}
        for name, col in aliases.items():
            ops = [x.op for x in task.cleaning_ops if x.column == name]
            parts = [hist[col]] + ([future[col]] if col in known else [])
            data = pd.concat(parts)
            original = data.copy()
            if col in targets or set(ops) & {"strip_unit","negative_to_zero","negative_to_nan","clip_iqr"}:
                parsed = numeric(data, "strip_unit" in ops)
                if (parsed.isna() & data.notna()).any():
                    raise ValueError(f"{name} 存在无法解析的数值，请检查单位或任务字段")
                data = parsed.astype(float)
            elif data.notna().any():
                # CSV fields arrive as strings to retain leading zeros in series IDs.
                parsed = numeric(data)
                if parsed.notna().equals(data.notna()):
                    data = parsed.astype(float)
            for op in ops:
                if op == "negative_to_zero":
                    data = data.clip(lower=0)
                elif op == "negative_to_nan":
                    data = data.mask(data < 0)
                elif op == "clip_iqr":
                    a,b = data.iloc[:periods].quantile([.25,.75])
                    if b > a:
                        data = data.clip(a-1.5*(b-a), b+1.5*(b-a))
                elif op == "ffill":
                    data = data.ffill()
                elif op == "zero":
                    data = data.fillna(0)
            hist[col] = data.iloc[:periods]
            if col in known:
                future[col] = data.iloc[periods:]
            changed[name] = int((~(original.eq(data).fillna(False) | (original.isna() & data.isna()))).sum())
        if periods < 3 or hist[targets].count().min() < 2:
            counts = {name:int(hist[aliases[name]].count()) for name in task.target_cols}
            reasons = (["历史不足 3 步"] if periods < 3 else []) + [f"{name} 有效观测不足 2 个" for name,n in counts.items() if n<2]
            skip(key,periods,counts,"；".join(reasons))
            continue
        if known and (group.index.intersection(future_index).size < horizon or future.isna().any().any()):
            raise ValueError(f"{key} 已知未来协变量未覆盖全部 {horizon} 步")
        contexts.append(hist.rename_axis("timestamp").reset_index().assign(item_id=str(key)))
        futures.append(future.rename_axis("timestamp").reset_index().assign(item_id=str(key)))
        audit.append(dict(series=str(key), inserted=periods-int((group.index<=cutoff).sum()), changed=changed))
    if not contexts:
        return pd.DataFrame(), pd.DataFrame(), aliases, audit
    return pd.concat(contexts, ignore_index=True), pd.concat(futures, ignore_index=True), aliases, audit


@lru_cache(maxsize=1)
def pipeline():
    from chronos import Chronos2Pipeline
    path = ROOT / (os.getenv("CHRONOS_MODEL_PATH") or "models/chronos-2")
    return Chronos2Pipeline.from_pretrained(path, device_map=os.getenv("CHRONOS_DEVICE","cpu"))


def forecast(frame: pd.DataFrame, task: Task, settings: Settings, skipped=None, origin=None):
    ids = task.id_col if isinstance(task.id_col,list) else ([task.id_col] if task.id_col else [])
    task.check(frame.columns)
    if not ids or settings.cross_learning:
        return _forecast_batch(frame, task, settings, skipped, origin)
    # Keep all timestamps and covariates of a business series in the same call.
    channels = len(task.target_cols) + len(task.past_covariates) + len(task.known_future_covariates)
    per_batch = max(1, settings.batch_size // channels)
    batch = frame.groupby(ids, sort=True, dropna=False).ngroup() // per_batch
    histories, predictions, audits = [], [], []
    for _, part in frame.groupby(batch, sort=True):
        hist, pred, audit = _forecast_batch(part, task, settings, skipped, origin)
        if not pred.empty:
            histories.append(hist); predictions.append(pred); audits.extend(audit)
    if not predictions:
        return pd.DataFrame(), pd.DataFrame(), audits
    return pd.concat(histories,ignore_index=True), pd.concat(predictions,ignore_index=True), audits


def _forecast_batch(frame, task, settings, skipped, origin=None):
    horizon = settings.prediction_length or task.prediction_length
    context, future, aliases, audit = prepare(frame, task, horizon, skipped, origin)
    if context.empty:
        return pd.DataFrame(), pd.DataFrame(), audit
    targets = [aliases[c] for c in task.target_cols]
    known = bool(task.known_future_covariates)
    recursive = settings.inference_mode == "recursive"
    history = context.copy()
    outputs = []
    with LOCK:
        if settings.cross_learning and context.groupby("item_id").timestamp.max().nunique() > 1:
            raise ValueError("跨系列学习要求各序列使用同一预测起点")
        model = pipeline()
        if min(settings.quantile_levels) < min(model.quantiles) or max(settings.quantile_levels) > max(model.quantiles):
            raise ValueError(f"模型支持的分位数范围为 {min(model.quantiles)} 至 {max(model.quantiles)}")
        for step in range(horizon if recursive else 1):
            block = future.groupby("item_id", sort=False).nth(step).copy() if recursive else future
            out = model.predict_df(history, future_df=block if known else None, target=targets,
                                   prediction_length=1 if recursive else horizon, freq=task.step,
                                   context_length=settings.context_length, quantile_levels=settings.quantile_levels,
                                   cross_learning=settings.cross_learning, batch_size=settings.batch_size)
            outputs.append(out)
            if recursive and step+1 < horizon:
                median = out.pivot(index=["item_id","timestamp"], columns="target_name", values="0.5")
                next_rows = block.merge(median, on=["item_id","timestamp"], validate="one_to_one")
                history = pd.concat([history, next_rows], ignore_index=True)
    inverse = {v:k for k,v in aliases.items()}
    pred = pd.concat(outputs, ignore_index=True)
    pred["target_name"] = pred.target_name.map(inverse)
    hist = context.melt(id_vars=["item_id","timestamp"], value_vars=targets, var_name="target_name", value_name="value")
    hist["target_name"] = hist.target_name.map(inverse)
    return hist, pred, audit
