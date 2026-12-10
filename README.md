# sentix

A small issue-triage agent instrumented with **Sentry Agent Tracing**, built for the
dev.to Sentry Agent Tracing Challenge (December 2026).

The interesting part is not the agent. It is the two runs of the same agent: the first one
is instrumented badly and behaves badly, and the second one is the same code after reading
the traces. Both runs are real, and every number in the write-up comes from the Sentry
project they produced.

## What the agent does

Given a bug report in plain English, it searches a small local issue tracker, reads the
matching issues, adds a `needs-triage` label to the right one, and leaves a one-sentence
triage comment. It acts through tools by replying with a single JSON object per step:

```json
{"tool": "search_issues", "args": {"query": "checkout rounding", "limit": 3}}
```

## Layout

| file | what it is |
| --- | --- |
| `agent.py` | v1, the naive version: no agent identity in the trace, no tool spans, unbounded tool output, a bare `json.loads`, no retry |
| `agent_v1_5.py` | v1 with only the JSON parsing repaired, kept because it is the run that hit the provider rate limit |
| `agent_v2.py` | v2, the same agent after the trace review: proper `gen_ai.invoke_agent` span, `gen_ai.execute_tool` spans, compact tool results, repaired JSON parsing, retries |
| `llm.py` | one model call, wrapped in a `gen_ai.chat` span with token usage |
| `tools.py` | the four tools over `data/issues.json`, plus the compact projections v2 uses |
| `measure.py` | the controlled comparison of full vs compact tool payloads (nothing sent to Sentry) |
| `data/issues.json` | 12 synthetic issues for the demo |
| `docs/` | screenshots used in the write-up |

## Setup

```bash
pip install sentry-sdk openai
export SENTRY_DSN='https://<key>@o<org>.ingest.sentry.io/<project>'
# optional: point at another OpenAI-compatible endpoint
export LLM_BASE_URL='https://text.pollinations.ai/openai'
export LLM_MODEL='openai'
python3 agent.py     "checkout totals rounding wrong for multi-currency carts"
python3 agent_v2.py  "checkout totals rounding wrong for multi-currency carts"
```

Model calls go to a free, keyless OpenAI-compatible endpoint serving an open-weight
model (gpt-oss-20b). No paid API, no key, no card.

## What the traces showed

* v1 appeared in the Agents view as "Sending LLM calls only, no agent or tool spans yet":
  it set `sentry.op` but not `gen_ai.operation.name`, so Sentry could not classify the run.
* v1 crashed 3 runs out of 3 on `JSONDecodeError` at step 1. The model answered
  `We need search issues.{"tool": ...}` and a bare `json.loads` died on the prose.
* v1.5 (parsing only) got one real tool call, then died at step 2 on
  `HTTP 402 - Free limit reached: 1 reply every 45 seconds per IP`, with no retry.
* v2 completed the same task: 5 model calls (2 of them rate-limited retries), 2 tool
  calls, 17 spans, 1.74 minutes, 1,347 prompt + 229 completion tokens.
* Tool results were flooding the prompt. Measured on the same step with only the tool
  result shape changed: 2,646 characters of payload cost 857 prompt tokens; the compact
  projection, 1,394 characters, cost 558. That is 35% fewer prompt tokens on that step,
  and the whole history is resent on every step after it.

## Disclosure

* The issue tracker is a synthetic dataset written for this demo (`data/issues.json`).
  Nothing in it comes from a real company's tracker.
* The code was written with an AI coding assistant, and the agent itself calls an
  open-weight model.
* Both agent versions are included on purpose. v1 is not a strawman: it is the version
  that was written first, and the defects listed at the top of `agent.py` are the ones
  the traces actually showed.

## Licence

MIT. See `LICENSE`.
