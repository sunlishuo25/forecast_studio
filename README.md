# Chronos-2 时序预测工作台

上传 CSV 或 Excel，选择时间、分组和目标字段，用本地 Chronos-2 批量预测。页面支持历史曲线、预测区间、逐步明细和 Excel 导出。手动模式不需要语言模型 API Key。

## 快速启动

使用 Python 3.11，在项目根目录执行：

```bash
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
python3.11 -m venv admin/.venv
admin/.venv/bin/python -m pip install -r admin/requirements.txt
python3.11 config/init_admin.py
```

将官方 `amazon/chronos-2` 权重（`config.json`、`model.safetensors`）放入 `models/chronos-2/`。如需在线需求解析，复制 `config/models.example.json` 为 `config/models.local.json`，只在本机填写配置。

构建管理界面（安装 Node.js 和 pnpm 9 后）：

```bash
(cd admin/web && pnpm install --frozen-lockfile && pnpm build)
```

在两个终端分别运行：

```bash
# 终端一：项目根目录，预测服务
.venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 8765
```

```bash
# 终端二：从项目根目录进入管理端
cd admin
.venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 9999
```

浏览器打开 `http://127.0.0.1:9999`，以 `admin` 登录，初始密码见本机 `config/admin.local.json`。进入「智能预测中心 → 预测工作台」，可用 `examples/case_01.xlsx` 验证流程。首次启动会创建管理数据库。仓库不包含真实业务数据、账号密钥、运行数据库或模型权重。

## 页面示意

上传与预览：

![示例表格预览](docs/screenshots/upload.png)

确认字段：

![选择时间、分组与预测目标](docs/screenshots/fields.png)

查看预测曲线：

![示例预测曲线与区间](docs/screenshots/forecast.png)

管理界面基于 vue-fastapi-admin，许可证保留在 `admin/LICENSE`。核心预测逻辑位于 `engine.py`。
