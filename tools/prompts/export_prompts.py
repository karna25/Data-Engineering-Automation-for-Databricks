"""Write the role prompts the backend sends to Claude into prompts/, one Markdown file per role.

The source of truth is app/backend/dbxauto/prompts.py. tests/backend/test_prompt_exports.py fails when the exported
files drift from it, so rerun this script after every prompt change:

    python tools/prompts/export_prompts.py
"""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "app" / "backend"))

from dbxauto.prompts import PROMPT_VERSION, ROLE_PROMPTS  # noqa: E402

TITLES = {
    "planning": "Planning",
    "development": "Development notebook generation",
    "qa": "Independent QA notebook generation",
    "development_repair": "Development repair",
    "qa_repair": "QA repair",
    "reporting": "Run reporting",
}


def render(role: str) -> str:
    fence = "`" * 3
    return (f"# {TITLES[role]} prompt (`{role}`)\n\n"
            f"Prompt version `{PROMPT_VERSION}`. Exported from `app/backend/dbxauto/prompts.py` by "
            f"`tools/prompts/export_prompts.py`; do not edit by hand.\n\n"
            f"{fence}text\n{ROLE_PROMPTS[role]}\n{fence}\n")


def main() -> None:
    out = ROOT / "prompts"
    out.mkdir(exist_ok=True)
    for role in ROLE_PROMPTS:
        (out / f"{role.replace('_', '-')}.md").write_text(render(role), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
