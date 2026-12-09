# frontend

原生 HTML/CSS/JS 单页，无需构建，由 `backend/app.py` 挂载在 `/`。

联调步骤：

1. 启动后端：`python -m uvicorn backend.app:app --port 8000`
2. 浏览器打开 <http://127.0.0.1:8000>
3. 契约见 [../docs/api-contract.md](../docs/api-contract.md)

当前能力：样本选择、图像缩放平移、GT 叠加、任务提交、SSE 进度、指标卡片。
待接：真实指标填充（后端就绪后从 `/api/sessions/{id}` 读取）。