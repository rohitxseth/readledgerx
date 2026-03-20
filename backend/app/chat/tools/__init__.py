"""
Auto-discovered tool registry.

To add a new tool:
  1. Create ``app/chat/tools/<name>.py``
  2. Add a ``DEFINITION`` dict (OpenAI function-calling schema)
  3. Add an ``async def execute(args: dict, context: dict) -> dict`` function

That's it — the tool is automatically registered and available to the LLM.
"""

import importlib
import logging
import pkgutil
from types import ModuleType

from app.chat import ui

logger = logging.getLogger(__name__)


def _discover_tools() -> dict[str, ModuleType]:
    """Walk every module in this package and register those that expose
    both ``DEFINITION`` and ``execute``."""
    registry: dict[str, ModuleType] = {}
    package_path = __path__  # type: ignore[name-defined]
    package_name = __name__

    for finder, module_name, is_pkg in pkgutil.iter_modules(package_path):
        if module_name.startswith("_"):
            continue
        fqn = f"{package_name}.{module_name}"
        try:
            mod = importlib.import_module(fqn)
        except Exception:
            logger.warning("Failed to import tool module %s", fqn, exc_info=True)
            continue

        defn = getattr(mod, "DEFINITION", None)
        exe = getattr(mod, "execute", None)
        if defn and callable(exe):
            tool_name = defn.get("function", {}).get("name", module_name)
            registry[tool_name] = mod
            logger.debug("Registered tool: %s (from %s)", tool_name, fqn)
        else:
            logger.debug("Skipped %s — missing DEFINITION or execute()", fqn)

    return registry


TOOLS = _discover_tools()
TOOL_DEFINITIONS = [mod.DEFINITION for mod in TOOLS.values()]


async def execute_tool(tool_name: str, args: dict, context: dict) -> dict:
    """Execute a tool by name."""
    tool = TOOLS.get(tool_name)

    if not tool:
        logger.warning("Unknown tool: %s", tool_name)
        return {
            "elements": [ui.text(f"Unknown tool: {tool_name}", style="error")],
            "suggestions": ["Help"],
            "metadata_updates": {},
        }

    logger.info("Executing tool: %s", tool_name)
    return await tool.execute(args, context)
