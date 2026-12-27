# 商序 ShopFlow · 运行与验证

[返回首页](../README.md) · [启动工作台](START_HERE.md) · [已记录的输出](../docs/replay.json)

本目录的脚本由 [安装器](../install.py) 放到完整工作区根目录。请在生成的工作区执行。只体验库存逻辑时，直接下载 [商序离线演示](../docs/ShopFlow.html)，或在公开仓库根目录运行 `python demo.py`。

| 文件 | 用途 |
| --- | --- |
| [start.cmd](start.cmd) | 在 Windows 安装依赖，启动本机 API 与 Vite |
| [verify_host.py](verify_host.py) | 创建临时 SQLite 库，以固定的模型响应驱动实际分支和工具调用 |
| [check.cmd](check.cmd) 和 [check.sh](check.sh) | 执行分支回放和 10 组回归用例 |

## 复核分支结果

在完整工作区执行 `uv run --frozen python verify_host.py`。结果中的 `forks` 应等于 2，`distinct_receipts` 和 `checkpoint` 应为真。若压缩包版本不同，安装器会在写入前停止，请勿跳过校验。

两组情景面对同一份初始教学数据，分别读取库存。工具在当前库存下返回 6 单可覆盖，在 10% 可用情景下返回 4 单可覆盖、2 单有缺口。测试脚本只在临时库中写入会话、回执和检查点。

## 本地模型配置

固定回放与试算都无需模型密钥。若要实际发送工作台草稿，先在生成的工作区根目录阅读随包 README 中的服务端配置，确认模型端点、模型名与凭据属于同一服务，并支持工具调用。只在本机设置环境变量，不要将包含密钥的文件提交到仓库。
