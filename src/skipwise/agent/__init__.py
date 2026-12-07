"""The agent feature: an LLM reads goals and writes build kits, with deterministic fallbacks.

Every LLM call goes through `llm.ask`, which has a timeout, a bounded retry count and
Pydantic validation, and raises `LlmFailure` with a reason on anything that goes wrong.
Callers catch it and fall back to a deterministic result, reporting which source produced
the answer and why (AGENTS.md, "LLM failure handling").
"""
