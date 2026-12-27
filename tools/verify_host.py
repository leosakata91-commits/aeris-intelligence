"""Offline integration probe. Runs a scripted tool turn in the actual host runtime."""

import asyncio
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

BASE = Path(__file__).resolve().parent
sys.path[:0] = [str(BASE / "backend"), str(BASE / "backend" / "tests")]
from test_domain_runtime import ProtocolModel, last_result
from voyager.application.agent_runtime import AgentRuntime
from voyager.application.service import BusinessService
from voyager.repository import Database
from voyager.settings import Settings
from voyager.seed import initialize_teaching_data
from voyager.infrastructure.agent_protocol import (
    ToolCallBlock,
    TextBlock,
)
from voyager.application.agent_runtime import RunControl
from voyager.application.domain_runtime import catalog
from shopflow.native import NAME


async def verify():
    observed = {}

    def script(messages, kwargs, turn):
        brief = next((m for m in messages if m.name == "task_brief"), None)
        if brief:
            percent = 10 if "压力" in str(brief.content) else 100
            if turn == 1:
                assert NAME in str(kwargs["tools"])
                return [
                    ToolCallBlock(
                        id="check-" + str(percent),
                        name=NAME,
                        input=json.dumps({"percent": percent}),
                    )
                ]
            value = last_result(messages)
            assert (
                value["status"] == "succeeded"
                and value["readOnly"]
                and value["percent"] == percent
            ), str(value)[:160]
            observed[percent] = value
            summary = f"可用比例 {percent}% 时，{value['summary']['short']} 单有缺口。"
            return [
                ToolCallBlock(
                    id="return-" + str(percent),
                    name="BranchSummary",
                    input=json.dumps(
                        {
                            "summary": summary,
                            "findings": [summary],
                            "missing": [],
                            "evidenceIds": [],
                        }
                    ),
                )
            ]
        if turn == 1:
            assert NAME in str(kwargs["tools"]) and "fork" in str(kwargs["tools"])
            return [
                ToolCallBlock(
                    id="branch-" + str(rate),
                    name="fork",
                    input=json.dumps(
                        {
                            "task": f"{label}履约试算，调用 scan_fulfillment，percent={rate}。"
                        },
                        ensure_ascii=False,
                    ),
                )
                for rate, label in [(100, "正常"), (10, "压力")]
            ]
        return [TextBlock(text="两项只读履约试算结束，没有变更库存。")]

    with TemporaryDirectory() as tmp:
        db = Database(Path(tmp) / "check.sqlite")
        initialize_teaching_data(db)
        rt = AgentRuntime(
            db,
            Settings(llm_key="", llm_context_window=65536),
            BusinessService(db),
            model_factory=lambda: ProtocolModel(script),
        )
        tenant, actor = "workspace-main", "owner"
        rt.bootstrap_resources(tenant)
        assert any(t["name"] == NAME for t in catalog())
        catalog_rows = rt.freeze_skill_catalog(tenant)
        sid = "skill-shopflow-triage"
        assert NAME in catalog_rows[sid]["allowedTools"]
        for branch in (True, False):
            ctl = RunControl(
                tenant, actor, "test-session", "test-run", tool_contract_version="r5"
            )
            kit = rt._toolkit(ctl, branch=branch, branch_id="child" if branch else None)
            assert (await kit.get_tool(NAME)).is_read_only
            if branch:
                assert not await kit.get_tool("fork")
            ctl.knowledge_only = True
            assert not await rt._toolkit(ctl).get_tool(NAME)
        session = rt.create_session(tenant, actor)
        run = await rt.submit(
            tenant, actor, session["id"], "请只读核对履约优先级", {"skillIds": [sid]}
        )
        for _ in range(500):
            result = rt.get_run(tenant, run["id"])
            if result["status"] not in ("running", "queued"):
                break
            await asyncio.sleep(0.02)
        assert result["status"] == "completed", str(result.get("error"))
        branches = result["branches"]
        assert len(branches) == 2 and all(
            b["status"] == "completed" for b in branches
        ), str([(b.get("error"), b["status"]) for b in branches])[:450]
        assert sorted(observed) == [10, 100], str(observed)[:150]
        assert observed[100]["total"] == observed[10]["total"] == 6
        assert observed[10]["summary"]["short"] == 2
        assert observed[100]["summary"]["short"] == 0
        refs = [set(b["result"]["evidenceIds"]) for b in branches]
        assert all(refs) and not refs[0].intersection(refs[1])
        await rt.shutdown()
        assert rt.get_session(tenant, session["id"])["checkpoint"]["context"]
        print(
            json.dumps(
                {
                    "model": "scripted",
                    "tool": NAME,
                    "result": result["status"],
                    "checkpoint": True,
                    "read_only": True,
                    "forks": len(branches),
                    "distinct_receipts": True,
                    "outcomes": {k: v["summary"] for k, v in observed.items()},
                }
            )
        )


if __name__ == "__main__":
    asyncio.run(verify())
