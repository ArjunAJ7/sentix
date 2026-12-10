"""Triage agent v1.5 - v1 with exactly one change: the reply is repaired before parsing.

Everything else is still naive: full tool results, no tool spans, no operation name on the
run span, no retry.

Known-by-design weaknesses (all of them showed up in real runs):
  * the run span carries sentry.op but no gen_ai.operation.name, so Sentry does not
    recognise the run as an agent;
  * tool calls get no spans at all, so tool time and tool errors are invisible;
  * search results come back with full bodies and every comment, so prompt tokens balloon;
  * the model's reply is parsed with a bare json.loads, so a fenced or chatty reply
    crashes the run;
  * there is no retry, so one provider hiccup ends the run.
"""
import json, os, sys, time
import sentry_sdk
import sentry_sdk.ai
from llm import chat
from tools import search_issues, get_issue, add_label, post_comment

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

def parse_action(text):
    """The one fix in v1.5: pull the json object out of whatever the model wrapped it in."""
    start = text.find("{")
    if start == -1:
        raise ValueError("no json in reply")
    depth = 0
    for i in range(start, len(text)):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return json.loads(text[start:i + 1])
    raise ValueError("unbalanced json")


TOOLS = {"search_issues": search_issues, "get_issue": get_issue,
         "add_label": add_label, "post_comment": post_comment}


def run(query):
    sentry_sdk.init(dsn=os.environ["SENTRY_DSN"], environment="development",
                    traces_sample_rate=1.0,
                    data_collection={"gen_ai": {"inputs": True, "outputs": True}})
    sentry_sdk.ai.set_conversation_id(f"triage-{int(time.time())}")
    messages = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": query}]
    total = {"prompt": 0, "completion": 0}

    with sentry_sdk.start_span(name="triage agent run",
                               attributes={"sentry.op": "gen_ai.invoke_agent"}) as span:
        step = 0
        for step in range(1, 7):
            text, usage = chat(messages)
            total["prompt"] += usage.get("prompt_tokens", 0)
            total["completion"] += usage.get("completion_tokens", 0)
            action = parse_action(text)
            messages.append({"role": "assistant", "content": text})
            name, args = action["tool"], action.get("args", {})
            print(f"[step {step}] {name} {json.dumps(args)[:100]}")
            if name == "finish":
                print("SUMMARY:", args.get("summary", ""))
                break
            result = TOOLS[name](**args)
            messages.append({"role": "user", "content": "tool result: " + json.dumps(result)})
        span.set_attribute("agent.steps", step)
        span.set_attribute("agent.tokens.prompt", total["prompt"])
        span.set_attribute("agent.tokens.completion", total["completion"])
    print("TOTAL TOKENS:", total)


if __name__ == "__main__":
    run(sys.argv[1] if len(sys.argv) > 1 else "checkout totals rounding wrong for multi-currency carts")
