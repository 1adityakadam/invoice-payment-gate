"""A private, anonymous identity per browser, so each visitor sees only their own history.

A random token is kept in a cookie. Only its hash is stored with saved work. This is not a login and it is
not used for rate limiting: clearing cookies or opening a private window simply starts with an empty history.
"""
import hashlib
import json
import re
import secrets

import streamlit as st

COOKIE = "invoice_gate_visitor"
_TOKEN = re.compile(r"[0-9a-f]{32}")


def _cookie():
    try:
        value = st.context.cookies.get(COOKIE, "")
    except Exception:
        return ""
    return value if isinstance(value, str) and _TOKEN.fullmatch(value) else ""


def _token():
    if "visitor_token" not in st.session_state:
        st.session_state["visitor_token"] = _cookie() or secrets.token_hex(16)
    return st.session_state["visitor_token"]


def visitor_id():
    """The hash that is stored next to this visitor's saved work."""
    return hashlib.sha256(_token().encode()).hexdigest()


def remember():
    """Call once per run. Writes the cookie until the browser sends it back."""
    token = _token()
    if _cookie() == token:
        return
    cookie = json.dumps(f"{COOKIE}={token}; Max-Age=31536000; Path=/; SameSite=Lax")
    st.html(f"<script>document.cookie = {cookie} + (location.protocol === 'https:' ? '; Secure' : '');</script>",
            unsafe_allow_javascript=True)
