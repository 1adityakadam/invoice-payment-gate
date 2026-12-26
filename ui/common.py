"""Small things every page uses: escaping, pills, money and dates."""
import html
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation

DECISION = {"approve": ("Approve", "ok"), "reject": ("Reject", "bad"), "hold_for_person": ("Hold for person", "warn")}
SOURCE = {"pdf-embedded": "Sample PDF", "pdf-ai": "PDF (AI read)", "sample": "Sample", "json": "JSON"}
SYMBOLS = {"USD": "$", "EUR": "€", "GBP": "£"}


def esc(value):
    """For our own HTML. The dollar sign too, or two of them on one line are drawn as a formula."""
    return html.escape(str(value)).replace("$", "&#36;")


def plain(value):
    """For Streamlit text that understands Markdown: text from a document must stay text."""
    return re.sub(r"([\\`*_\[\]<>#$~|!:])", r"\\\1", str(value))


def pill(rec):
    label, cls = DECISION.get(rec, (rec, "gray"))
    return f'<span class="pill {cls}"><i></i>{esc(label)}</span>'


def money(value, currency=None):
    """An amount with its currency sign. Not escaped."""
    code = str(currency or "USD").upper()
    sign = SYMBOLS.get(code, code + " ")
    try:
        return f"{sign}{Decimal(str(value)):,.2f}"
    except InvalidOperation:
        return str(value)


def now_label():
    return datetime.now().strftime("%b %d, %Y, %H:%M")


def pretty_when(iso):
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).strftime("%b %d, %Y, %H:%M UTC")
    except Exception:
        return str(iso)[:16]
