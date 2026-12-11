"""The prompts/ folder must match the role prompts the backend actually sends."""
import importlib.util
import pathlib

from dbxauto.prompts import ROLE_PROMPTS

ROOT = pathlib.Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("export_prompts", ROOT / "tools" / "prompts" / "export_prompts.py")
export_prompts = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(export_prompts)


def test_every_role_prompt_is_exported_and_current():
    for role in ROLE_PROMPTS:
        path = ROOT / "prompts" / f"{role.replace('_', '-')}.md"
        assert path.exists(), f"{path} missing: run python tools/prompts/export_prompts.py"
        assert path.read_text(encoding="utf-8") == export_prompts.render(role), \
            f"{path.name} is stale: run python tools/prompts/export_prompts.py"
