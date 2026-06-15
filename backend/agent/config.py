"""Environment-backed configuration."""

import os


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


LLM_BASE_URL = _env("LLM_BASE_URL", "https://api.regolo.ai/v1")
LLM_API_KEY = _env("LLM_API_KEY")
MODEL = _env("MODEL", "qwen3-coder-next")

MOCK_API_BASE_URL = _env("MOCK_API_BASE_URL", "https://aldente.yellowtest.it").rstrip("/")
MOCK_API_TOKEN = _env("MOCK_API_TOKEN")

PUBLIC_BASE_URL = _env("PUBLIC_BASE_URL", "http://localhost:8000").rstrip("/")

# Agent loop bounds (latency budget is 30s per /ask).
MAX_STEPS = int(_env("AGENT_MAX_STEPS", "7"))
LLM_TIMEOUT = float(_env("LLM_TIMEOUT", "17"))
API_TIMEOUT = float(_env("API_TIMEOUT", "12"))
# Wall-clock budget guard for /ask. ASK_BUDGET = stop starting new tool rounds;
# ASK_HARD_LIMIT = absolute in-loop wall budget (leaves headroom under the 30s ceiling).
ASK_BUDGET = float(_env("AGENT_ASK_BUDGET", "22"))
ASK_HARD_LIMIT = float(_env("AGENT_ASK_HARD_LIMIT", "28"))
PAGE_LIMIT = 200  # API max page size
AGGREGATE_ROW_CAP = 2000  # safety cap when paging through for aggregates
