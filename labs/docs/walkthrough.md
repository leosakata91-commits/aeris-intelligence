# 复现与接入

## 先验证三条业务约束

**1. 同一个订单退两次是否会抬高成交额？** 运行下面的 SQL，观察有成功退款的订单中，按流水连接时重复计算的实付。与 insights.sales 对照。评估脚本另算订单合计与成功退款合计，避免用同一条查询验证自身。

```sql
WITH counts AS (
  SELECT order_id, count(*) AS n
  FROM refunds WHERE success=1 GROUP BY order_id
)
SELECT count(*) AS affected_orders, sum((n-1)*paid) AS overcount_fen
FROM counts JOIN orders ON orders.id=counts.order_id WHERE n>1;
```

**2. 为什么有缺货风险，采购清单里却没有它？** 风险提示比较现货和交期内的预测需求，分配器优化的目标则是可覆盖缺口对应的标价毛利。售出量作为需求代理，历史销量不扣金额退款。预测从次日起覆盖交期加 7 天，每个 SKU 的缺口等于目标量减现货和在途，最低为 0。采购单价和预算按整元，数量按批次。

对每个 SKU 枚举从 0 到刚好覆盖缺口的批数。每个选项的价值为 min(采购件数, 缺口) × (标价 − 成本)。保留每种支出对应的最佳组合，并剪掉更贵且收益不高的状态。若目标值相同选更便宜的组合。这一假设没有计入持有成本、退款风险、滞销和到货时间，不能把分数当作实际增加的利润。若付款金额带折扣，模型仍用标价。可自行加入额外的最低服务水平约束并重新跑穷举验证。

**3. 为什么审批不直接增加现货？** 通过后货物仍在运输途中。状态转换为 pending → approved → received，或 pending → rejected。审批时在 BEGIN IMMEDIATE 写事务内重算快照，不接受浏览器自报的明细与金额。每笔预算独立，未做跨单总预算控制。模拟订单和草稿按请求号去重，同一目标状态的重复命令返回原状态，不重复记账。页面申请用新请求号，两个相同草稿可以共存，但首笔审批改变库存后另一笔将失效。

## 模型选工具（可选）

仅有三个环境变量全部设置时才启用。SHOPFLOW_URL 为供应商提供的完整 HTTPS Chat Completions 地址，SHOPFLOW_MODEL 为支持工具调用的模型名，SHOPFLOW_KEY 通过本地环境或密钥管理器传入。不要把凭证写进源码、命令历史、截图或发到聊天中。重新启动服务使配置生效。

- 仅将输入的问题与工具定义发给配置的服务。问题里不要包含真实客户资料。销售数据和采购明细只在本地处理。
- 模型只选择 sales、risk、budget、review 或 unknown。只接受一个 read_report 调用，参数为封闭枚举。服务超时、非法参数或未知工具回退到规则路由。回答是本地模板。分析周期与预算取自页面，问题中的数字不会改写参数。
- 不支持多轮记忆、自由 SQL 或模型审批。API 本身没有员工鉴权，人工确认是单机应用流程，切勿直接暴露给公网。
- 可在 /docs 中 POST /api/ask，输入 {"days":7,"budget":20000,"question":"全店经营复盘"}。返回 source 和 trace。离线期望 sales → inventory → allocate。

## Voyager 本地快照适配（可选）

只对你有权读取且已一致备份的本地 SQLite 副本使用。无需安装 Voyager。支持 merchant_products(tenant_id, data_json)，要求 JSON 中包含 merchantId、sku、stock、reserved、quarantined。保守地用总量减预留与隔离，缺字段或口径不一致会拒绝。请先确认你的版本 stock 包含隔离库存。不要把业务副本或策略表放进公开仓库。

本地策略 CSV 使用 UTF-8，如下表所示。把示例 SKU 换成对应商品，只计算文件中列出的商品。目标库存、在途、标价、成本和批量由使用者提供，与网页模拟数据隔离。

```csv
sku,target,inbound,price,cost,batch
A1,30,2,100,50,4
```

```bash
python bridge.py --db /path/to/copy.sqlite3 --tenant T --merchant A --policy /path/to/policy.csv --budget 500
python -m unittest test_shopflow.Contracts.test_erp -v
```

测试样本中总量 28、预留 4、隔离 3，可用 21。扣除在途 2 后差 7 件，整批采购 8 件，共 400 元。输出 JSON 到终端，不回写任一系统。若你的版本仅使用远程交易中心或不同表结构，请勿混用。

## 开发复现顺序

从 store.py 建表和固定数据开始，自己用 SQL 算一遍近七日净额。再读 insights.py，把交期缓冲从 7 天改为 3 天，预测哪些采购数量会变，比较运行结果。最后跑 test_shopflow.Sandbox.test_concurrent_approvals，解释为什么第二个请求应当收到 409。测试命令会新建临时库，不修改演示状态。
