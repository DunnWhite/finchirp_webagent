# web_agent

前后端分离的网页聊天室，用户通过网页与运行在本机电脑上的只读版 finchirp agent 对话。

## 设计
- 前端：原生 HTML/CSS/JS 单页，可独立静态部署，`API_BASE` 指向后端
- 后端：Python FastAPI + uvicorn，复用 finchirp 的 LLM / tools / config
- 能力：只读 agent，仅开放 read_file / glob / grep，路径限制在配置的根目录内
- 通信：`POST /api/chat` SSE 流式返回，事件 delta / tool / tool_result / done / error
- 鉴权：Bearer token；CORS 白名单配置
- 会话：内存 dict，session_id -> 消息历史

## 结构
- `backend/main.py`：FastAPI 入口，/api/chat SSE、/api/new、/api/health，托管 frontend 静态页
- `backend/agent.py`：只读 agent 循环，复用 finchirp 的 LLM/tools/config，工具白名单 + 路径沙箱
- `frontend/index.html`：聊天室单页，fetch 读 SSE 流式渲染

## 配置（环境变量）
- `WEB_AGENT_ROOT`：只读沙箱根目录，默认 `D:\editing\finchirp`
- `WEB_AGENT_TOKEN`：访问口令，留空则不需要
- `WEB_AGENT_ORIGINS`：CORS 白名单，默认 `*`
- `WEB_AGENT_HOST` / `WEB_AGENT_PORT`：默认 127.0.0.1:8000

## 启动
`cd backend && python main.py`，浏览器打开 http://localhost:8000

## 状态
- 前后端已接通，SSE 流式输出、工具调用展示、路径沙箱已验证
