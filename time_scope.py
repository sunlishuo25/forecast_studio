"""Resolve the business horizon against the selected series, before inference."""
from typing import Literal
import json
import re
import pandas as pd
from pydantic import Field
from schema import Strict

SECONDS = {'s': 1, 'min': 60, 'H': 3600, 'D': 86400, 'W': 604800}
ISO_TIMESTAMP = re.compile(r'^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}:\d{2})(?:(\.\d*[1-9])0*|\.0+)?$')


def timestamp_key(match):
    date, time, fraction = match.groups()
    return f'{date}T{time}{fraction or ""}'


def sort_keys(values):
    return values.astype('string').str.replace(ISO_TIMESTAMP, timestamp_key, regex=True)

class Scope(Strict):
    start: str = ''
    end: str = ''
    order: Literal['asc','desc'] = 'asc'
    amount: int = Field(gt=0)
    unit: Literal['s','min','H','D','W','steps']
    interval: str | None = Field(None, pattern=r'^[1-9]\d{0,4}(s|min|H|D|W)$')


def resolve(frame, plan, scope):
    plan.check(frame.columns)
    col = plan.time_col
    # Compare Excel datetime strings and their ISO previews with the same key.
    text = sort_keys(frame[col])
    start = ISO_TIMESTAMP.sub(timestamp_key, scope.start)
    end = ISO_TIMESTAMP.sub(timestamp_key, scope.end)
    if start and end and start > end:
        raise ValueError('起始值不能大于截止值（按字符串比较）')
    keep = text.notna()
    if start: keep &= text >= start
    if end:
        # A date-only upper bound includes timestamps on that calendar day.
        day_only = bool(re.fullmatch(r'\d{4}-\d{2}-\d{2}', end))
        keep &= (text.str.slice(0,10) if day_only else text) <= end
    frame = frame.loc[keep]
    if frame.empty: raise ValueError('筛选范围内没有数据')
    ids = plan.id_col if isinstance(plan.id_col,list) else [plan.id_col] if plan.id_col else []
    dates = pd.to_datetime(frame[col],format='mixed',errors='raise')
    keys = frame[ids].copy(); keys[col] = dates
    keys = keys.sort_values([*ids,col]); grouped = keys.groupby(ids,dropna=False) if ids else None
    delta = (grouped[col].diff() if ids else keys[col].diff()).dt.total_seconds()
    if delta.eq(0).any(): raise ValueError('同一分组存在重复时间，请核对分组字段或先汇总数据')
    interval = scope.interval
    if not interval:
        counts = delta.dropna().value_counts()
        sec = int(counts.index[0]) if len(counts) else 0
        # Require repeated evidence in each group; allow occasional missing observations.
        hits = delta.eq(sec); valid = delta.notna()
        if ids:
            evidence = keys[ids].assign(hits=hits, valid=valid).groupby(ids,dropna=False)[['hits','valid']].sum()
            supported = ((evidence.hits>=2)&(2*evidence.hits>evidence.valid)).all()
        else: supported = hits.sum()>=2 and 2*hits.sum()>valid.sum()
        if not sec or not supported or (delta.dropna()%sec!=0).any():
            return frame, {'needs_interval':True}
        unit = next(u for u in reversed(SECONDS) if sec%SECONDS[u]==0)
        interval = f'{sec//SECONDS[unit]}{unit}'
    freq = pd.Timedelta(interval.replace('H','h').replace('W','w')).total_seconds()
    if (delta.dropna()%freq!=0).any(): raise ValueError('确认的间隔与实际时间戳不对齐')
    steps = scope.amount if scope.unit=='steps' else scope.amount*SECONDS[scope.unit]/freq
    if not (1<=steps<=2048 and int(steps)==steps): raise ValueError('预测范围必须对应 1 至 2048 个完整数据步，请调整预测范围')
    step = pd.Timedelta(seconds=freq)
    if scope.end:
        cutoff=pd.Timestamp(scope.end)
        if day_only and step<pd.Timedelta(days=1):
            cutoff += ((pd.Timedelta(days=1)-pd.Timedelta(nanoseconds=1))//step)*step
    else:
        cutoff=dates[frame[plan.target_cols].notna().any(axis=1)].max()
    if pd.isna(cutoff): raise ValueError('没有历史目标，无法确定统一预测基准日')
    if ((cutoff-dates)%step!=pd.Timedelta(0)).any(): raise ValueError('截止值与输入时间轴不对齐，请调整截止值或每步间隔')
    window={'cutoff':cutoff.isoformat(),'forecast_start':(cutoff+step).isoformat(),'forecast_end':(cutoff+int(steps)*step).isoformat()}
    preview = frame.sort_values(col,key=sort_keys,ascending=scope.order=='asc',kind='stable').head(5)
    return frame, {**window,'granularity':interval,'prediction_length':int(steps),'rows':len(frame),'preview':json.loads(preview.to_json(orient='records',date_format='iso'))}
