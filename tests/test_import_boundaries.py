"""Verify the standalone plugin obeys whatsapp-service's public plugin API boundary."""

from __future__ import annotations

import ast
from pathlib import Path

SOURCE_ROOT = Path(__file__).parent.parent / "src" / "wa_action_daily_doc"


def _imports(path: Path) -> list[str]:
  names: list[str] = []
  for node in ast.walk(ast.parse(path.read_text())):
    if isinstance(node, ast.Import):
      names.extend(alias.name for alias in node.names)
    elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
      names.append(node.module)
  return names


def test_plugin_imports_only_whatsapp_core_api_and_no_restricted_modules():
  for path in sorted(SOURCE_ROOT.rglob("*.py")):
    for module_name in _imports(path):
      top_level = module_name.split(".")[0]
      assert top_level not in {"subprocess", "neonize", "wa_actions"}, (
        f"{path.name} imports forbidden module {module_name}"
      )
      if top_level == "whatsapp_core":
        assert module_name == "whatsapp_core.api", (
          f"{path.name} imports internal whatsapp_core module {module_name}"
        )
