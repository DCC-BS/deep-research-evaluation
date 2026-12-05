"""The production engine (DCC-BS/bebbi-deep-research), run from a checkout in its own venv.

Variant `path`: the checkout to run (default: ../bebbi-deep-research), so two versions can be compared side by side.
Same benchmark mode and preset per task as research-agent. The service's personal-data gate is off: the task sets
contain no personal data and the evaluation stack has no GLiNER server.
"""

import json
import os
import subprocess
import tempfile
from pathlib import Path

from eval.candidates.research_agent import preset_for
from eval.common import DE_REPORT_CONTRACT, FIRECRAWL_URL, METER_URL, ROOT, Task, meter_key

DEFAULT_PATH = ROOT.parent / "bebbi-deep-research"

# Runs inside the checkout's venv: task JSON on stdin, result JSON to the file in argv[1] (the engine logs to stdout).
_RUN = """
import asyncio, json, os, sys
from bebbi_deep_research.engine.config import load_config
from bebbi_deep_research.services.jobs import close_agent, make_agent_factory
from bebbi_deep_research.utils.app_config import AppConfig

t = json.load(sys.stdin)
settings = AppConfig.from_env(os.environ)
agent = make_agent_factory(load_config(settings.presets_path), settings)(t["tag"])

async def go():
    try:
        return await agent.run(t["question"], t["preset"], t["depth"], requirements=t["requirements"])
    finally:
        await close_agent(agent)

r = asyncio.run(go())
with open(sys.argv[1], "w") as f:
    json.dump({"report": r.report, "plan": r.plan, "stats": r.stats, "usage": r.usage, "ledger": r.ledger},
              f, ensure_ascii=False, default=str)
"""


def bebbi_dr(task: Task, tag: str, variant: dict | None = None) -> dict:
    variant = variant or {}
    path = ROOT / Path(variant.get("path") or DEFAULT_PATH).expanduser()  # relative paths: to this repo
    question, requirements = task.prompt, ""
    if DE_REPORT_CONTRACT in task.prompt:  # the report contract shapes the writing only
        question, requirements = task.prompt.replace(DE_REPORT_CONTRACT, "").strip(), DE_REPORT_CONTRACT.strip()
    preset = variant.get("preset") or preset_for(task)
    depth = variant.get("depth") or (task.depth if task.set == "de" else "standard")
    key = meter_key(tag)
    env = {
        **os.environ,
        "RA_TOKEN": "eval", "HMAC_SECRET": "eval", "IS_PROD": "false", "PYDANTIC_AI_NO_BANNER": "1",
        "RA_LLM_BASE_URL": f"{METER_URL}/v1", "RA_LLM_API_KEY": key,
        "RA_SEARCH_URL": f"{METER_URL}/serper/search", "RA_SEARCH_KEY": key,
        "RA_FIRECRAWL_URL": FIRECRAWL_URL, "RA_FIRECRAWL_KEY": os.environ.get("FIRECRAWL_API_KEY", ""),
        "RA_PII_ENABLED": "false", "RA_DATABASE_URL": "sqlite:///:memory:",
    }
    env.pop("VIRTUAL_ENV", None)  # else uv warns and may pick this repo's venv
    job = {"tag": tag, "question": question, "preset": preset, "depth": depth, "requirements": requirements}
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "result.json"
        proc = subprocess.run(["uv", "run", "--project", str(path), "--frozen", "python", "-c", _RUN, str(out)],
                              input=json.dumps(job), capture_output=True, text=True, env=env, cwd=path)
        if proc.returncode:
            raise RuntimeError(f"bebbi-deep-research failed:\n{(proc.stdout + proc.stderr)[-4000:]}")
        res = json.loads(out.read_text())
    return {"article": res["report"], "preset": preset, "depth": depth, "plan": res["plan"], "stats": res["stats"],
            "usage_by_step": res["usage"].get("by_step"), "evidence": res["ledger"]}
