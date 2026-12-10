"""One model call through the OpenAI-compatible endpoint.

The model is an open-weight one served by a free, keyless public endpoint
(gpt-oss-20b). Sentry's OpenAI integration instruments this call automatically:
the gen_ai.chat span, the model name and the token usage all come from the
integration, not from code here.
"""
import os
from openai import OpenAI

BASE_URL = os.environ.get("LLM_BASE_URL", "https://text.pollinations.ai/openai")
MODEL = os.environ.get("LLM_MODEL", "openai")
_client = OpenAI(base_url=BASE_URL, api_key="not-needed")


def chat(messages, max_tokens=700, temperature=0.2):
    resp = _client.chat.completions.create(
        model=MODEL, messages=messages, max_tokens=max_tokens, temperature=temperature)
    usage = resp.usage
    return resp.choices[0].message.content or "", {
        "prompt_tokens": getattr(usage, "prompt_tokens", 0),
        "completion_tokens": getattr(usage, "completion_tokens", 0),
        "total_tokens": getattr(usage, "total_tokens", 0),
    }
