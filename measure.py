"""Controlled measurement: the same step-2 prompt with the two tool-result shapes."""
import json, os, time
os.environ["SENTRY_DSN"] = ""            # measurement only, nothing sent to Sentry
from llm import chat
from tools import search_issues, search_issues_compact
import agent as v1mod
import agent_v2 as v2mod

Q = "checkout totals rounding wrong for multi-currency carts"
full = search_issues(Q, 10)
compact = search_issues_compact(Q, 10)
print("payload chars  full:", len(json.dumps(full)), " compact:", len(json.dumps(compact)))

base = [{"role": "system", "content": v1mod.SYSTEM}, {"role": "user", "content": Q},
        {"role": "assistant", "content": '{"tool": "search_issues", "args": {"query": "%s", "limit": 10}}' % Q}]

for label, payload, wait in (("full", full, 0), ("compact", compact, 48)):
    if wait:
        time.sleep(wait)
    msgs = base + [{"role": "user", "content": "tool result: " + json.dumps(payload)}]
    text, usage = chat(msgs, max_tokens=300)
    print(f"{label:8s} prompt_tokens={usage['prompt_tokens']:5d} "
          f"completion={usage['completion_tokens']:4d} reply={text[:60]!r}")
