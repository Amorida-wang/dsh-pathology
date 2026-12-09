# backend

FastAPI 后端，实现 [../docs/api-contract.md](../docs/api-contract.md)。

```bash
python -m pip install -r backend/requirements.txt
python -m uvicorn backend.app:app --reload --port 8000
```

当前状态：路由与契约已就位；`session.run_task` 是骨架，接 DSH SDK 后即变成真跑。
接口返回示例见 `docs/api-contract.md`，前端可先用它做联调。