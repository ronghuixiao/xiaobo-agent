from .time_tool import TimeTool
from .calculator import CalculatorTool
from .memory_tool import MemoryQueryTool
from .task_query import TaskQueryTool
from ..registry import ToolRegistry

__all__ = ["TimeTool", "CalculatorTool", "MemoryQueryTool", "TaskQueryTool", "build_registry"]


def build_registry(memory):
    registry = ToolRegistry()
    for tool in (TimeTool(), CalculatorTool(), MemoryQueryTool(memory), TaskQueryTool(memory)):
        registry.register(tool)
    return registry
