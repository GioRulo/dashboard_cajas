# services/ai_providers.py
import os

def chat(messages, model=None, timeout=30):
    """
    Único provider: OpenAI (Chat Completions).
    - Cambias el modelo con AI_MODEL en .env
    - Evitamos temperature porque algunos modelos (gpt-5*) no la aceptan
    """
    key = (os.getenv("OPENAI_API_KEY") or "").strip()
    if not key:
        raise RuntimeError("Falta OPENAI_API_KEY (revisa .env y load_dotenv(override=True))")

    model = model or (os.getenv("AI_MODEL") or "gpt-5-mini")

    from openai import OpenAI
    client = OpenAI(api_key=key)

    # Nota: NO mandamos temperature para evitar 400 con algunos gpt-5*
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
