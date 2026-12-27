---
name: shopflow-triage
description: 从紧急程度和可用库存判断跨店履约顺序，只读模拟，不改订单。
when_to_use: 同一商品被多家店下单、截止时间临近、希望预判缺货或检查履约先后。
required_context: 以登录工作区和当前店铺为准。缺少时限不得代填。
output_requirements: 给出时限范围、订单统计、缺口数量与待复核事项，注明试算未锁库。
related_actions: []
allowed_tools: [scan_fulfillment, query_orders, query_inventory, fork, load_skill]
version: 1.0.0
tool_contract: r5
---
# 履约优先级核对

1. percent 默认 100。要求压力测试时将 100 与指定比例交给两个只读分支分别试算，标明假设，不把情景缺货当成当前事实。先调用 scan_fulfillment。hours 仅标记临期，统计包括更晚的未完结订单。单店结果只模拟本店需求，不可相加。
2. 核对回执 scope、at、total、truncated。覆盖、缺货、待核实互斥，临期可与三者重叠。缺口为各单在试算时刻所缺件数，不能简单加总成采购单。
3. 需要交叉验证时，可 fork 只读分支核对商品可用量与订单状态。缺货原因不明确时只说观察结果。保留回执中的订单编号，不自造编号。
4. 已预留不二次占用，共用主仓不按店铺倍增。任一行不足则整单跳过，后续小单可能优先得到库存。不得称已审批、已发货或已锁库。
