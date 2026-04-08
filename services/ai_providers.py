import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from config import get_setting


def chat(messages, model=None, timeout=30):
    key = (get_setting("ai", "api_key", "OPENAI_API_KEY") or "").strip()
    if not key:
        raise RuntimeError("Falta OPENAI_API_KEY (configúralo en /config o en las variables de entorno)")

    model = model or (get_setting("ai", "model", "AI_MODEL") or "gpt-4o-mini")

    from openai import OpenAI
    client = OpenAI(api_key=key)

    resp = client.chat.completions.create(
        model=model,
        messages=messages,
        timeout=timeout,
    )

    text = ""
    try:
        text = (resp.choices[0].message.content or "").strip()
    except Exception:
        text = ""

    used_model = getattr(resp, "model", model)
    return text, used_model, "OpenAI"
