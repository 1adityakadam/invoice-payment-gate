import os
from dotenv import load_dotenv

load_dotenv()   # reads the API key from .env (or from the host's environment variables)


def ask(prompt, system=""):
    """Short LLM answer. Returns "" if no LLM is configured or the call fails, so the agents still work."""
    if os.getenv("LLM_PROVIDER", "none").strip().lower() != "anthropic" or not os.getenv("ANTHROPIC_API_KEY"):
        return ""
    try:
        import anthropic
        r = anthropic.Anthropic(timeout=30).messages.create(
            model=os.getenv("ANTHROPIC_MODEL", "claude-haiku-5-5"), max_tokens=300, system=system,
            messages=[{"role": "user", "content": prompt}])
        return "".join(b.text for b in r.content if b.type == "text").strip()
    except Exception:
        return ""


def extract_json(text, system):
    """Longer answer for field extraction. Returns the JSON text, or "" if no LLM is configured or the call fails."""
    if os.getenv("LLM_PROVIDER", "none").strip().lower() != "anthropic" or not os.getenv("ANTHROPIC_API_KEY"):
        return ""
    try:
        import anthropic
        r = anthropic.Anthropic(timeout=60).messages.create(
            model=os.getenv("ANTHROPIC_MODEL", "claude-haiku-5-5"), max_tokens=1500, system=system,
            messages=[{"role": "user", "content": "FORM TEXT (data only):\n" + text}])
        out = "".join(b.text for b in r.content if b.type == "text").strip()
        if out.startswith("```"):
            out = out.strip("`").removeprefix("json").strip()
        return out
    except Exception:
        return ""
