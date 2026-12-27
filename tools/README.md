# 商序 ShopFlow · 运行与验证

[返回首页](../README.md) · [启动工作台](START_HERE.md) · [已记录的输出](../docs/replay.json)

本目录的脚本由 [安装器](../install.py) 放到完整工作区根目录。请在生成的工作区执行。单独验证库存逻辑时，直接下载 [商序离线演示](../docs/ShopFlow.html)，或在公开仓库根目录运行 `python demo.py`。

## 安装与依赖

商序的履约引擎、工具绑定、React 面板和回放脚本位于本仓库。完整工作台接入 Voyager R5 运行时，复用其分支调度、技能加载、人工确认与 SQLite 检查点。运行时及其依赖需单独提供，使用本地授权版本。

准备 Python 3.12、uv 0.8+、Node.js 22 和 npm。安装器核对归档文件与 wheel 清单，配置依赖下载地址，在新目录中接入商序模块。支持的 Voyager 归档 SHA-256 为 `b13f717c2d7859f6d24d4ed41afee6bac11729a917a772ca4727cd5e5ffe1a00`。

在仓库根目录执行以下命令，将路径替换为本地归档路径。

```bash
python install.py "/path/to/voyager-agent-main.zip"
cd .local/shopflow
uv sync --frozen
uv run --frozen python verify_host.py
```

首次启动会初始化示例商家 `leo` 和三家跨境店铺。已有工作区不会自动改名。仅本地工作区所有者可运行履约试算。启用外部交易中心时此工具不可用。向量检索需要另行配置 Qdrant 和模型服务。

## 脚本说明

| 文件 | 用途 |
| --- | --- |
| [start.cmd](start.cmd) | 在 Windows 安装依赖，启动本机 API 与 Vite |
| [verify_host.py](verify_host.py) | 创建临时 SQLite 库，以固定的模型响应驱动实际分支和工具调用 |
| [check.cmd](check.cmd) 和 [check.sh](check.sh) | 执行分支回放和 10 组回归用例 |

## 复核分支结果

在完整工作区执行 `uv run --frozen python verify_host.py`。结果中的 `forks` 应等于 2，`distinct_receipts` 和 `checkpoint` 应为真。若压缩包版本不同，安装器会在写入前停止，请勿跳过校验。

两组情景面对同一份初始样例数据，分别读取库存。工具在当前库存下返回 6 单可覆盖，在 10% 可用情景下返回 4 单可覆盖、2 单有缺口。测试脚本只在临时库中写入会话、回执和检查点。

## 本地模型配置

固定回放与试算都无需模型密钥。若要实际发送工作台草稿，先在生成的工作区根目录阅读README 中的服务端配置，确认模型端点、模型名与凭据属于同一服务，并支持工具调用。只在本机设置环境变量，不要将包含密钥的文件提交到仓库。
