"""The planner only chooses read tools. Numbers come from the local database."""

import json
import os
import re
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict

from insights import allocate, inventory, sales


class Tools(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    intent: Literal["sales", "risk", "budget", "review", "unknown"]


def rules(question):
    if re.search("审批|批准|入库|采购下单|执行|删除|修改|转账", question):
        return "unknown"
    profit = re.search("销售|净额|营收|退款|下滑|环比|成交|下降", question)
    stock = re.search("补货|库存|断货|缺货|采购|预算", question)
    if (profit and stock) or re.search("经营概览|经营复盘|巡检", question):
        return "review"
    if profit:
        return "sales"
    if re.search("采购|预算|补货|分配", question):
        return "budget"
    return "risk" if stock else "unknown"


def enabled():
    return all(os.getenv("SHOPFLOW_" + x) for x in ("MODEL", "URL", "KEY"))


def route(question):
    if not enabled():
        return rules(question), "本地规则"
    tool = {
        "name": "read_report",
        "description": "仅选择分析任务。净销售额变化 sales，库存风险 risk，补货预算 budget，综合经营 review，"
        "写操作、超范围或不明确用 unknown。使用页面当前周期与预算。",
        "parameters": Tools.model_json_schema(),
    }
    try:
        res = httpx.post(
            os.environ["SHOPFLOW_URL"],
            timeout=12,
            headers={"Authorization": "Bearer " + os.environ["SHOPFLOW_KEY"]},
            json={
                "model": os.environ["SHOPFLOW_MODEL"],
                "messages": [{"role": "user", "content": question}],
                "tools": [{"type": "function", "function": tool}],
                "tool_choice": "auto",
            },
        )
        res.raise_for_status()
        (call,) = res.json()["choices"][0]["message"]["tool_calls"]
        func = call["function"]
        if func["name"] != "read_report":
            raise ValueError("Unknown function")
        return Tools.model_validate(json.loads(func["arguments"])).intent, "模型选工具"
    except (ValueError, httpx.HTTPError, KeyError, IndexError, TypeError):
        return rules(question), "模型不可用，已切回规则"


def answer(db, intent, days, budget):
    lines, trace = [], []
    if intent in ("sales", "review"):
        s = sales(db, days)
        now, prev = s["current"], s["previous"]
        low, delta = s["changes"][0]
        trace.append("sales")
        lines.append(
            f"近{days}天净销售额 ¥{now['net'] / 100:,.2f}，较前期变化 "
            f"¥{(now['net'] - prev['net']) / 100:+,.2f}。其中实付变化 "
            f"¥{(now['gross'] - prev['gross']) / 100:+,.2f}，退款变化 "
            f"¥{(now['refunds'] - prev['refunds']) / 100:+,.2f}。"
        )
        if delta < 0:
            lines.append(
                f"负向贡献最大的是{low}（¥{delta / 100:,.2f}），需核查销量与促销记录。"
            )
    if intent in ("risk", "budget", "review"):
        items = inventory(db)
        trace.append("inventory")
        urgent = [p["name"] for p in items if p["urgent"]]
        lines.append(
            "仅按现货，交期内有缺货风险的商品为" + "、".join(urgent) + "。"
            if urgent
            else "现货能覆盖预测交期需求。"
        )
        if intent != "risk":
            plan = allocate(items, budget)
            trace.append("allocate")
            lines.append(
                f"预算 ¥{budget:,}，建议分配 ¥{plan['spent']:,}，"
                f"涉及 {len(plan['lines'])} 个 SKU。请核对明细后手动发起申请。"
            )
    return {
        "text": "\n".join(lines)
        or "我只能分析当前全店销售、库存与补货预算。请用页面控件选择参数，审批须手动操作。",
        "trace": trace,
    }
