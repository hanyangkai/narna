"""Tool-calling customer agent for shop chat (optional per shop)."""

from .flags import agent_mode_enabled
from .loop import AgentOutcome, run_agent

__all__ = ["AgentOutcome", "agent_mode_enabled", "run_agent"]
