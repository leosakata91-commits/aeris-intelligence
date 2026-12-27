#!/bin/sh
set -eu
cd "$(dirname "$0")"
uv run --frozen python verify_host.py
uv run --frozen python -m pytest -q backend/tests/test_r5_fork_concurrency.py backend/tests/test_agent_harness.py backend/tests/test_framework_context.py backend/tests/test_framework_resilience.py backend/tests/test_agent_recovery_usage.py backend/tests/test_agent_skill_lifecycle.py backend/tests/test_langchain_agent.py backend/tests/test_runtime_idempotency.py backend/tests/test_knowledge_v2_core.py backend/tests/test_stock_conflict_recovery.py
