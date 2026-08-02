"""Shared system prompts. Split out because both cli.py and runtime/server.py
need the same default -- duplicating a prompt string invites drift."""

from __future__ import annotations

DEFAULT_SYSTEM = (
    "You are a coding agent working in the current directory. "
    "Use tools to inspect and change files. Prefer graph queries over grep. "
    "Stop as soon as the task is done and say what you changed."
)
