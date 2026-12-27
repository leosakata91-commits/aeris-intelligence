"""Bindings for the Voyager R5 runtime. No write capability is exposed."""

import asyncio
from typing import Literal

from pydantic import BaseModel, Field, ConfigDict
from voyager.application.skill_dependency import require_skill_dependency
from voyager.application.domain_tools.references import References
from voyager.errors import DomainError
from voyager.infrastructure.langchain_agent import FunctionTool
from .engine import scan

NAME = "scan_fulfillment"
DESCRIPTION = "只读履约试算。按发货截止时间模拟共享库存竞争，列出待核实、缺货和库存覆盖的订单。hours 为紧急阈值，含逾期。仅供判断，不会审单或锁库存。"


class Options(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    percent: Literal[10, 50, 100] = Field(
        default=100,
        description="可用库存比例。100 为当前，50 或 10 为压力情景，情景不能作为实际缺货依据。",
    )
    hours: Literal[6, 12, 24, 48] = 12
    limit: int = Field(default=10, ge=1, le=30)


def descriptor():
    return dict(
        name=NAME,
        description=DESCRIPTION,
        readOnly=True,
        branchAllowed=True,
        timeoutSeconds=45,
        confirmationRequired=False,
        contractVersion="r5",
        permission="SCOPED",
        inputSchema=Options.model_json_schema(),
    )


def report(service, tenant, actor, scope, params):
    # Limit this integration to the local owner. Remote commerce needs its own scope mapping.
    if actor != "owner" or getattr(service, "commerce", None) is not None:
        raise DomainError("LOCAL_ONLY", "仅供本地工作区所有者使用", 403)
    data = service.state(tenant, actor)
    try:
        return scan(data, scope=scope, **params.model_dump())
    except ValueError:
        raise DomainError("INVALID_SCOPE", "请重新选择可用店铺", 422) from None


def attach(tools, runtime, control, branch_id, permission):
    if (
        control.knowledge_only
        or control.actor != "owner"
        or getattr(getattr(runtime, "business", None), "commerce", None) is not None
    ):
        return

    async def run(**payload):
        require_skill_dependency(control, NAME, branch_id=branch_id)
        active = (
            control.branch_skills.get(branch_id, [])
            if branch_id
            else control.skill_snapshots
        )
        if active and not any(NAME in s.get("allowedTools", []) for s in active):
            raise DomainError("SKILL_TOOL_DENIED", "当前技能未开放履约试算", 403)
        context = control.context or {}
        scope = context.get("shopId") or context.get("shopScope") or "all"
        result = await asyncio.to_thread(
            report,
            runtime.business,
            control.tenant,
            control.actor,
            scope,
            Options(**payload),
        )
        projected = {
            "status": "succeeded",
            "scenarioOnly": result["percent"] != 100,
            **result,
        }
        projected["receipt_ref"] = References(runtime.db, control).receipt(
            NAME,
            payload,
            {"scope": scope, **Options(**payload).model_dump()},
            result,
            projected,
        )
        return runtime._chunk(projected)

    tools.append(
        FunctionTool(
            run,
            name=NAME,
            description=DESCRIPTION,
            input_schema=Options,
            is_read_only=True,
            is_concurrency_safe=False,
            permission=permission,
        )
    )
