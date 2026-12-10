"""Triage agent v2 - same agent, instrumented and fixed after reading the v1 traces."""
import json, os, re, sys, time
import sentry_sdk
import sentry_sdk.ai
from llm import chat
from tools import (search_issues_compact, get_issue_compact, add_label,
                   post_comment)

SYSTEM = """You are an issue triage agent for an engineering team.
You act by replying with ONE json object and nothing else, in this shape:
{"tool": "<tool name>", "args": {...}}
Tools:
  search_issues {"query": str, "limit": int}
  get_issue {"issue_id": str}
  add_label {"issue_id": str, "label": str}
  post_comment {"issue_id": str, "text": str}
  finish {"summary": str}
Label the most relevant issue with "needs-triage" and leave a one-sentence triage comment.
When you are done, use the finish tool."""

TOOLS = {"search_issues": search_issues_compact, "get_issue": get_issue_compact,
         "add_label": add_label, "post_comment": post_comment}
AGENT = "triage-agent"


def parse_action(text):
    """FIX 1: models wrap json in prose or fences. Repair before giving up."""
    cleaned = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass
    start, depth = None, 0
    for i, ch in enumerate(cleaned):
        if ch == "{":
            if start is None:
                start = i
            depth += 1
        elif ch == "}" and start is not None:
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(cleaned[start:i + 1])
                except json.JSONDecodeError:
                    break
    raise ValueError("reply was not json")


def chat_with_retry(messages, attempts=3, span=None):
    """FIX 2: a provider hiccup or rate limit used to end the run."""
    for i in range(attempts):
        try:
            return chat(messages)
        except Exception as exc:                      # noqa: BLE001
            if i == attempts - 1:
                raise
            # the endpoint states its own window ("1 reply every 45 seconds"); respect it
            wait = 45 if "402" in str(exc) or "Free limit" in str(exc) else 2 ** i
            if span is not None:
                span.set_attribute("agent.retry.count", i + 1)
                span.set_attribute("agent.retry.reason", type(exc).__name__)
            print(f"  retry {i + 1} after {wait}s ({type(exc).__name__})")
            time.sleep(wait)


def run(query):
    sentry_sdk.init(dsn=os.environ["SENTRY_DSN"], environment="development",
                    traces_sample_rate=1.0,
                    data_collection={"gen_ai": {"inputs": True, "outputs": True}})
    sentry_sdk.ai.set_conversation_id(f"triage-{int(time.time())}")
    messages = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": query}]
    total = {"prompt": 0, "completion": 0}

    # FIX 3: the run span now carries the operation name Sentry needs to see an agent.
    with sentry_sdk.start_span(
        name=f"invoke_agent {AGENT}",
        attributes={"sentry.op": "gen_ai.invoke_agent",
                    "gen_ai.operation.name": "invoke_agent",
                    "gen_ai.agent.name": AGENT,
                    "gen_ai.provider.name": "cloudflare-workers-ai",
                    "gen_ai.request.model": os.environ.get("CF_MODEL", "@cf/meta/llama-3.1-8b-instruct")},
    ) as span:
        step = 0
        for step in range(1, 7):
            text, usage = chat_with_retry(messages, span=span)
            total["prompt"] += usage.get("prompt_tokens", 0)
            total["completion"] += usage.get("completion_tokens", 0)
            try:
                action = parse_action(text)
            except ValueError as exc:
                # FIX 4: tell the model what went wrong instead of crashing the run.
                print(f"[step {step}] unparseable reply, asking again ({exc})")
                messages.append({"role": "assistant", "content": text})
                messages.append({"role": "user", "content":
                                 "That was not a single json object. Reply with only the json."})
                continue
            messages.append({"role": "assistant", "content": json.dumps(action)})
            name, args = action.get("tool"), action.get("args", {}) or {}
            print(f"[step {step}] {name} {json.dumps(args)[:100]}")
            if name == "finish":
                print("SUMMARY:", args.get("summary", ""))
                break
            if name not in TOOLS:
                messages.append({"role": "user", "content": f"unknown tool {name}"})
                continue
            # FIX 5: every tool run is its own span, with errors marked on it.
            with sentry_sdk.start_span(
                name=f"execute_tool {name}",
                attributes={"sentry.op": "gen_ai.execute_tool",
                            "gen_ai.operation.name": "execute_tool",
                            "gen_ai.tool.name": name,
                            "gen_ai.agent.name": AGENT,
                            "gen_ai.tool.call.arguments": json.dumps(args)[:1000]},
            ) as tool_span:
                try:
                    result = TOOLS[name](**args)
                except Exception as exc:               # noqa: BLE001
                    tool_span.status = "error"
                    tool_span.set_attribute("error.type", type(exc).__name__)
                    result = {"error": f"{type(exc).__name__}: {exc}"}
                payload = json.dumps(result)
                tool_span.set_attribute("gen_ai.tool.call.result", payload[:2000])
                tool_span.set_attribute("tool.result.chars", len(payload))
            messages.append({"role": "user", "content": "tool result: " + payload})
        span.set_attribute("agent.steps", step)
        span.set_attribute("agent.tokens.prompt", total["prompt"])
        span.set_attribute("agent.tokens.completion", total["completion"])
    print("TOTAL TOKENS:", total)


if __name__ == "__main__":
    run(sys.argv[1] if len(sys.argv) > 1 else "checkout totals rounding wrong for multi-currency carts")
