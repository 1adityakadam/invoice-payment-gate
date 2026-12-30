"""No test may touch the network, the real Supabase project or a paid model.
The empty values are set before anything is imported, so .env cannot turn either of them on."""
import os
import sys
from pathlib import Path

for name in ("SUPABASE_URL", "SUPABASE_SERVICE_KEY", "ANTHROPIC_API_KEY", "LANGFUSE_PUBLIC_KEY",
             "LANGFUSE_SECRET_KEY"):
    os.environ[name] = ""
os.environ["LLM_PROVIDER"] = "none"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from gate import limits, llm, pdf_reader, storage  # noqa: E402


@pytest.fixture(autouse=True)
def clean_state(monkeypatch):
    for name in ("SUPABASE_URL", "SUPABASE_SERVICE_KEY", "ANTHROPIC_API_KEY", "OCR_MODEL", "ANTHROPIC_MODEL",
                 "LIMIT_BURST", "LIMIT_BURST_SECONDS", "LIMIT_DAILY", "LIMIT_SITE_DAILY", "CLIENT_IP_HEADER"):
        monkeypatch.setenv(name, "")
        if name.startswith(("LIMIT", "CLIENT", "OCR", "ANTHROPIC_MODEL")):
            monkeypatch.delenv(name)
    monkeypatch.setenv("LLM_PROVIDER", "none")
    limits._memory.clear()
    pdf_reader._cache.clear()
    llm._notes.clear()
    storage._next_purge = 0.0


@pytest.fixture
def llm_on(monkeypatch):
    """Looks switched on to the app. Tests that use it must replace the call itself."""
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "not-a-real-key")
