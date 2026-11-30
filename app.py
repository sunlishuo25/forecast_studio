import io
import json
from typing import Literal
import pandas as pd
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from report import build_report
from time_scope import Scope, resolve
from engine import ROOT, forecast
from intelligence import parse, facts_for, analyze, profile
from schema import Settings, Task

app=FastAPI(title="时序预测工作台")
app.mount("/assets",StaticFiles(directory=ROOT/"web"),name="assets")
Provider=Literal["astral","deepseek","glm"]


def read(file):
    suffix=(file.filename or "").lower()
    try:
        if suffix.endswith(".csv"):
            raw=file.file.read()
            try:
                frame=pd.read_csv(io.BytesIO(raw),dtype=object,encoding="utf-8-sig")
            except UnicodeDecodeError:
                frame=pd.read_csv(io.BytesIO(raw),dtype=object,encoding="gb18030")
        elif suffix.endswith(".xlsx"):
            with pd.ExcelFile(file.file,engine="openpyxl") as book:
                if len(book.sheet_names)!=1:
                    raise ValueError("请上传单 Sheet 工作簿")
                frame=book.parse(0,dtype=object)
        else:
            raise ValueError("支持 .xlsx 或 .csv")
        frame.columns=frame.columns.map(str)
        if frame.empty:
            raise ValueError("表格为空")
        return frame
    except Exception as e:
        raise HTTPException(422,f"读取失败：{e}") from None


@app.get("/")
def index():
    return FileResponse(ROOT/"web/index.html")


@app.get("/example")
def example():
    return FileResponse(ROOT/"examples/日销量与排期.xlsx",filename="日销量与排期.xlsx")


@app.post("/api/profile")
def inspect(file:UploadFile=File(...), task:str|None=Form(None), scope:str|None=Form(None), selected_columns:str|None=Form(None)):
    if scope is not None:
        try:
            return resolve(task_frame(file,selected_columns),Task.model_validate_json(task),Scope.model_validate_json(scope))[1]
        except (ValueError,TypeError) as e:
            raise HTTPException(422,str(e)) from None
    frame=read(file)
    data,aliases=profile(frame,"")
    def preview(rows):
        return json.loads(rows.to_json(orient="values", date_format="iso", force_ascii=False))
    return dict(columns=list(frame.columns), aliases=aliases, profile=data,
                preview={"first10": preview(frame.head(10)), "last5": preview(frame.tail(5))})


def task_frame(file, selected_columns):
    frame = read(file)
    if selected_columns is None:
        return frame
    columns = json.loads(selected_columns)
    if not isinstance(columns, list) or not columns or not all(isinstance(c, str) and c in frame.columns for c in columns):
        raise ValueError("请选择数据表中的有效字段")
    return frame.loc[:, frame.columns.isin(columns)]


@app.post("/api/parse")
def parse_task(file:UploadFile=File(...), demand:str=Form(...), provider:Provider=Form(...), business:bool=Form(False), selected_columns:str|None=Form(None)):
    try:
        return parse(task_frame(file, selected_columns),demand,provider,business=business)
    except (ValueError,TypeError) as e:
        raise HTTPException(422,str(e)) from None


def records(frame):
    return json.loads(frame.to_json(orient="records",date_format="iso",double_precision=10))


@app.post("/api/predict")
def predict(file:UploadFile=File(...),task:str=Form(...),settings:str=Form("{}"),
            provider:Literal["local","astral","deepseek","glm"]=Form("local"), scope:str|None=Form(None), selected_columns:str|None=Form(None), report_only:bool=Form(False), demand:str=Form("")):
    try:
        plan=Task.model_validate_json(task)
        params=Settings.model_validate_json(settings)
        frame=task_frame(file, selected_columns)
        origin=None
        if scope is not None:
            limits=Scope.model_validate_json(scope)
            frame,resolved=resolve(frame,plan,limits)
            if resolved.get('needs_interval'): raise ValueError('无法可靠识别数据间隔，请先确认')
            plan=plan.model_copy(update={k:resolved[k] for k in ('granularity','prediction_length')})
            params.prediction_length=None
            origin=pd.Timestamp(resolved["cutoff"])
        skipped=[]
        hist,pred,audit=forecast(frame,plan,params,skipped,origin)
        if report_only:
            ids=plan.id_col if isinstance(plan.id_col,list) else [plan.id_col] if plan.id_col else []
            curves=[]
            if not hist.empty:
                for (key,target),g in hist.groupby(["item_id","target_name"],sort=False):
                    g=g.sort_values("timestamp")
                    curves.append({"keys":json.loads(key) if isinstance(plan.id_col,list) else [key] if ids else [],
                                   "target":target,"start":g.timestamp.iloc[0].isoformat(),"values":json.loads(g.value.to_json(orient="values"))})
            return {"window":{k:resolved[k] for k in ("cutoff","forecast_start","forecast_end")} if scope else None,"chart":{"ids":ids,"step_ms":int(plan.step.total_seconds()*1000),"levels":params.quantile_levels,"series":curves},"report":build_report(pred,frame,plan,params,skipped,demand,limits.model_dump() if scope else None,provider),"count":len(pred),"successful_groups":len(audit),"skipped_count":len(skipped)}
        analysis=analyze(facts_for(hist,pred),provider) if not pred.empty else {"status":"无可预测分组", "rows":[]}
        return dict(history=records(hist),forecast=records(pred),cleaning=audit,analysis=analysis,skipped=skipped,successful_groups=len(audit),
                    task=plan.model_dump(),settings=params.model_dump(),model="Chronos-2")
    except (ValueError,TypeError,ValidationError) as e:
        raise HTTPException(422,str(e)) from None


@app.post("/api/export")
def export(result:dict):
    out=io.BytesIO()
    sheets=result.get("report") if "report" in result else {"预测":result["forecast"],"历史":result["history"],"趋势":result["analysis"]["rows"],
            "清洗":result["cleaning"],"任务":[result["task"]],"参数":[result["settings"]],
            "模型":[{"预测模型":result["model"],"分析状态":result["analysis"]["status"]}]}
    if result.get("skipped"):
        sheets["跳过分组"]=[{**r['groups'], '分组标识':r['series'], '历史跨度（步）':r['history_steps'],
                         **{f'{k} 有效观测数':v for k,v in r['observations'].items()}, '原因':r['reason']} for r in result['skipped']]
    with pd.ExcelWriter(out,engine="openpyxl") as writer:
        for name,rows in sheets.items():
            pd.DataFrame(rows).to_excel(writer,index=False,sheet_name=name)
            for row in writer.sheets[name].iter_rows():
                for cell in row:
                    if cell.data_type=="f":
                        cell.data_type="s"
    out.seek(0)
    return StreamingResponse(out,media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition":"attachment; filename=forecast.xlsx"})
