"""Authenticated calls to the local Chronos worker, isolated from the admin Python runtime."""
import os
import logging
import time
import httpx
from fastapi import APIRouter, HTTPException, Request, Response

log = logging.getLogger("uvicorn.error")
WORKER_URL = os.environ.get("FORECAST_WORKER_URL", "http://127.0.0.1:8765").rstrip("/")
router = APIRouter(tags=["时序预测"])


def forward(path):
    async def endpoint(request: Request):
        headers = {}
        if "content-type" in request.headers:
            headers["content-type"] = request.headers["content-type"]
        started = time.monotonic()
        # The worker sends its first response byte only after inference and analysis.
        timeout = httpx.Timeout(600, connect=5, read=None if path == '/api/predict' else 600)
        try:
            async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
                result = await client.request(
                    request.method, WORKER_URL + path,
                    headers=headers, content=request.stream(),
                )
        except httpx.RequestError as exc:
            log.warning("forecast proxy: path=%s error=%s elapsed=%.1fs", path, type(exc).__name__, time.monotonic()-started)
            if isinstance(exc, httpx.TimeoutException):
                raise HTTPException(504, "与预测服务通信超时，未收到本次完整结果。") from None
            if isinstance(exc, httpx.ConnectError):
                raise HTTPException(503, "无法连接本地预测服务，请检查预测服务地址和端口。") from None
            raise HTTPException(502, "与预测服务的连接已中断，未收到完整结果。") from None
        log.info("forecast proxy: path=%s status=%s elapsed=%.1fs", path, result.status_code, time.monotonic()-started)
        keep = {k: result.headers[k] for k in ("content-type", "content-disposition") if k in result.headers}
        return Response(result.content, status_code=result.status_code, headers=keep)
    return endpoint


for name, label in {"example":"下载示例", "profile":"数据画像", "parse":"解析任务",
                    "predict":"执行预测", "export":"导出结果"}.items():
    path = "/example" if name == "example" else "/api/" + name
    router.add_api_route("/" + name, forward(path), methods=["GET" if name == "example" else "POST"],
                         name="forecast_" + name, summary=label)
