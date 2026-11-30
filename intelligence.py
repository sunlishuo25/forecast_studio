import json
import os
import re
import httpx
import numpy as np
import pandas as pd
from dotenv import load_dotenv
from engine import ROOT, numeric
from schema import Task

load_dotenv(ROOT/".env")
MODELS = ("astral", "deepseek", "glm")


def model_config(provider):
    path = ROOT / "config/models.local.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text()).get(provider, {})


HINTS = ("timestamp","date","time","sku","sales","quantity","qty","price","promotion","station","platform","平台","日期","时间","商品","销量","订单","活动","促销","价格","星期","月末","站点","温度","客流","库存","流量","节假日","设备","销售额","湿度","折扣","渠道")


def profile(frame, demand):
    aliases = {}
    columns, masked = {}, pd.DataFrame(index=frame.index)
    for i, name in enumerate(frame):
        hint = next((h for h in HINTS if h in name.lower()), "字段")
        alias = f"C{i+1}_{hint}"
        aliases[name] = alias
        s = frame[name]
        info = {"missing":int(s.isna().sum()), "distinct":int(s.nunique())}
        is_time = hint in ("日期","时间","timestamp","time","date") or pd.api.types.is_datetime64_any_dtype(s)
        sample = s.dropna().astype(str).head(10)
        if is_time or (len(sample) and sample.str.match(r"^\d{4}[-/]\d{1,2}[-/]\d{1,2}").all()):
            dates = pd.to_datetime(s, errors="coerce", format="mixed")
            delta = dates.dropna().drop_duplicates().sort_values().diff().dt.total_seconds()
            info["interval_seconds"] = {str(k):int(v) for k,v in delta.value_counts().head(8).items()}
            info["unordered"] = bool(dates.dropna().diff().dt.total_seconds().lt(0).any())
            masked[alias] = (dates-dates.min()).dt.total_seconds()
        elif hint not in ("sku","商品","站点","设备") and not sample.empty and numeric(sample, True).notna().mean()>.7:
            n = numeric(s, True)
            q1,q3 = n.quantile([.25,.75])
            info.update(negative=int((n<0).sum()), non_numeric=int((s.notna() & pd.to_numeric(s,errors="coerce").isna()).sum()),
                        iqr_outliers=int(((n<q1-1.5*(q3-q1))|(n>q3+1.5*(q3-q1))).sum()))
            masked[alias] = np.sign(n)*np.ceil(n.abs().rank(pct=True)*5)
        else:
            codes = pd.factorize(s)[0]
            masked[alias] = [f"类别{c+1}" if c>=0 else None for c in codes]
        columns[alias] = info
    pattern = "|".join(re.escape(k) for k in sorted(aliases,key=len,reverse=True))
    rewritten = re.sub(pattern, lambda m:aliases[m.group()], demand)
    def records(d):
        return json.loads(d.to_json(orient="records"))
    return {"rows":len(frame),"columns":columns,"first10":records(masked.head(10)),
            "last5":records(masked.tail(5)),"request":rewritten}, aliases


def chat(provider, system, payload):
    cfg = model_config(provider)
    url = cfg.get("base_url", "").rstrip("/")
    key = cfg.get("api_key")
    if not url or not key or not cfg.get("model"):
        raise ValueError(f"请在 config/models.local.json 填写 {provider} 的地址、密钥和模型名")
    body = dict(model=cfg["model"], messages=[
        {"role":"system","content":system},{"role":"user","content":json.dumps(payload,ensure_ascii=False)}])
    if provider=="astral":
        body["reasoning_effort"]=cfg.get("reasoning_effort","medium")
    try:
        response=httpx.post(url+"/chat/completions",headers={"Authorization":"Bearer "+key},json=body,timeout=120)
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"]
    except httpx.HTTPStatusError as e:
        raise ValueError(f"{provider} 网关返回 HTTP {e.response.status_code}") from None
    except (httpx.HTTPError, KeyError, IndexError, TypeError) as e:
        raise ValueError(f"{provider} 请求失败：{type(e).__name__}") from None


def parse(frame, demand, provider, business=False):
    payload, aliases = profile(frame,demand)
    skill=(ROOT/"skills/ts_task_parser_skill.md").read_text()
    if business:
        skill += (ROOT/'skills/workbench_scope.md').read_text()
    result = chat(provider, skill, payload)
    if business:
        from time_scope import Scope
        data=json.loads(result)
        scope=Scope.model_validate(data.pop('scope', {}))
        return {**decode_task(json.dumps(data),aliases).model_dump(), 'scope':scope.model_dump()}
    return decode_task(result, aliases)


def decode_task(raw, aliases):
    task = Task.model_validate_json(raw).check(aliases.values())
    inverse={v:k for k,v in aliases.items()}
    data=task.model_dump()
    data["time_col"]=inverse[task.time_col]
    if isinstance(task.id_col,list):
        data["id_col"]=[inverse[c] for c in task.id_col]
    elif task.id_col:
        data["id_col"]=inverse[task.id_col]
    for field in ("target_cols","past_covariates","known_future_covariates"):
        data[field]=[inverse[c] for c in data[field]]
    for op in data["cleaning_ops"]:
        op["column"]=inverse[op["column"]]
    return Task.model_validate(data)


ADVICE={"上涨":{"review_capacity":"复核可用容量与补充计划","monitor":"跟踪实际值并复核预测"},
        "下降":{"review_commitments":"复核已安排的资源投入","monitor":"跟踪实际值并复核预测"},
        "持平":{"maintain":"维持当前安排并观察偏差","monitor":"跟踪实际值并复核预测"}}


def facts_for(hist,pred):
    facts=[]
    histories=hist.sort_values("timestamp",kind="stable").groupby(["item_id","target_name"],sort=False)["value"]
    for (item,target), group in pred.groupby(["item_id","target_name"],sort=False):
        past=histories.get_group((item,target))
        recent=past.tail(len(group)).dropna()
        if recent.empty:
            recent=past.dropna().tail(1)
        a,b=round(float(recent.mean()),3),round(float(group["0.5"].mean()),3)
        facts.append(dict(ref=f"S{len(facts)+1}",series=item,target=target,history_mean=a,forecast_mean=b,
                          history_count=len(recent),steps=len(group),
                          history_missing=int(past.isna().sum()), history_last=round(float(past.dropna().iloc[-1]),3),
                          median_first=round(float(group["0.5"].iloc[0]),3),
                          median_last=round(float(group["0.5"].iloc[-1]),3),
                          median_min=round(float(group["0.5"].min()),3),
                          median_max=round(float(group["0.5"].max()),3),direction="上涨" if b>a else "下降" if b<a else "持平"))
    return facts


def analyze(facts,provider):
    safe=[{k:v for k,v in f.items() if k not in ("series","target")} for f in facts]
    status="规则摘要"
    choices={}
    if provider!="local":
        prompt=("基于事实返回 JSON 对象，唯一字段 rows。每项原样返回 ref,history_mean,forecast_mean,direction，"
                "advice 字段只返回建议字典的英文键，例如 monitor。各方向可选建议："+json.dumps(ADVICE,ensure_ascii=False))
        try:
            rows=json.loads(chat(provider,prompt,safe))["rows"]
            if len(rows)!=len(facts):
                raise ValueError("条数不符")
            by_ref = {row["ref"]: row for row in rows}
            for f in facts:
                row = by_ref[f["ref"]]
                keys = ("ref", "history_mean", "forecast_mean", "direction")
                if set(row) != set(keys) | {"advice"} or any(row[k] != f[k] for k in keys):
                    raise ValueError("字段、数值或方向与事实不符")
                allowed = ADVICE[f["direction"]]
                advice = row["advice"]
                if advice not in allowed:
                    advice = next((key for key, label in allowed.items() if label == advice), None)
                if advice is None:
                    raise ValueError("建议未列入当前方向的白名单")
                choices[f["ref"]] = advice
            status="模型事实校验通过"
        except (ValueError,KeyError,TypeError) as e:
            choices={}
            status=f"规则回退（{str(e)[:100]}）"
    return {"status":status,"rows":[dict(f,advice=ADVICE[f["direction"]][choices.get(f["ref"],"monitor")]) for f in facts]}
