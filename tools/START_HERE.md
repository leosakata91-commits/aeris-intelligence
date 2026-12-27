# 商序 ShopFlow · 多平台商家经营 Agent

**第一次打开**　先双击 `ShopFlow.html`，用电脑浏览器看本地示例。不需要联网、登录或配置密钥。选「剩余 50%」，再切换「全部店铺」和「天猫旗舰店」。同一笔 TM-301 在全店视角缺 3 件，单店视角库存充足。原因是京东店更早截止的订单先占用了试算中的 5 件库存。这一步没有改动真实库存。

## 启动完整工作台

1. 将文件夹解压到较短的可写路径，如 `D:\ShopFlow`。首次安装依赖需联网。建议 Python 3.12、uv 0.8+、Node.js 22 和 npm。
2. Windows 双击 `start.cmd`。等后端与前端都启动完成，再打开 [本地工作台](http://127.0.0.1:5180/#overview)。若先看到连接失败，确认 [健康检查](http://127.0.0.1:8001/api/health) 后刷新。请勿同时运行两份服务。
3. 在总览的「履约优先级」选择「压力试算 · 可用 10%」，点击「查看依据」。工作台使用三家跨境店铺的教学数据，和独立 HTML 的国内店铺是两组样本。首次初始化的 6 单里，基准可覆盖 6 单，压力情景可覆盖 4 单，2 单有缺口。
4. 「生成核查提问」只填充草稿。试算无需密钥。对话需要在服务端配置可用的工具调用模型，配置说明见 [运行环境说明](README.md)。勿把密钥放进前端、截图或版本库。使用本地演示数据时无需接入外部商家服务。
5. 用完在两个窗口分别按 Ctrl+C 停止。下次启动保留已有工作区。不要把含业务数据的工作区上传到公开仓库。

macOS 和 Linux 可在解压目录运行以下命令，最后一行另开终端执行。

```bash
uv sync --frozen
npm --prefix frontend ci --ignore-scripts --no-audit --no-fund
uv run --frozen python -m uvicorn voyager.server:app --app-dir backend --host 127.0.0.1 --port 8001
npm --prefix frontend run dev -- --strictPort
```

## 看懂一次 Agent 运行

运行 `uv run --frozen python verify_host.py`。脚本在临时库播种样例，以脚本模拟模型响应，父会话分出两个只读分支，分别调用 `scan_fulfillment`，最后检查两个分支是否各有独立回执、会话是否保存检查点。不会使用付费模型。

建议依次阅读 `backend/shopflow/engine.py` 的 scan、`backend/shopflow/native.py` 的 attach、`skills/shopflow-triage/SKILL.md` 和 `frontend/src/Dispatch.tsx`。Windows 运行 `check.cmd`，其他系统运行 `sh check.sh` 可执行回放与选定的 10 组回归测试。

底层运行环境保留 Voyager 接口、配置键和原技术文档。这份工作区供本地使用。
