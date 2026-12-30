"""Traces in Langfuse: one per review, a step per agent, and the person's decision on the same trace.

Switched on by LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY. Only ids, rule codes, the recommendation and the
agents' one line logs are sent, never the PDF, bank accounts or line items. A tracing failure never stops a review.
"""
import logging
import os
from functools import lru_cache

log = logging.getLogger(__name__)


def enabled():
    return bool(os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY"))


@lru_cache(maxsize=1)
def client():
    from langfuse import Langfuse
    return Langfuse()


def _context(review_id):
    """The same review id always gives the same trace, so a later decision lands beside the agents' steps."""
    return {"trace_id": client().create_trace_id(seed=review_id)}


def summary(state):
    out = {"invoice_id": state["invoice_id"], "log": state["logs"][-1] if state["logs"] else "",
           "concerns": [c["code"] for c in state["concerns"]]}
    if state["case"]:
        out["recommendation"] = state["case"]["recommendation"]
    return out


def traced(name, node):
    """The same node, timed and recorded as one step of the review's trace."""
    def run(state):
        if not enabled() or not state.get("review_id"):
            return node(state)
        try:
            span = client().start_observation(name=name, as_type="agent", trace_context=_context(state["review_id"]),
                                              input={"invoice_id": state["invoice_id"]})
        except Exception as error:
            log.warning("tracing failed: %s", type(error).__name__)
            return node(state)
        try:
            out = node(state)
            span.update(output=summary(out))
            return out
        except Exception as error:
            span.update(level="ERROR", status_message=type(error).__name__)
            raise
        finally:
            span.end()
    return run


def decision(review_id, invoice_id, decided, recommendation):
    if not enabled():
        return
    try:
        client().create_event(name="human-decision", trace_context=_context(review_id),
                              output={"invoice_id": invoice_id, "decision": decided,
                                      "recommendation": recommendation})
    except Exception as error:
        log.warning("tracing failed: %s", type(error).__name__)


def flush():
    """Send what is waiting. Short lived programs call this before they exit."""
    if enabled():
        try:
            client().flush()
        except Exception as error:
            log.warning("tracing failed: %s", type(error).__name__)
