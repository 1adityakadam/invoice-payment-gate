"""Invoice Payment Gate. Start with: streamlit run streamlit_dashboard.py

The pages are in ui/, the reading, rules, limits and storage in gate/.
"""
import streamlit as st

from gate import visitor
from ui import design, smooth_scroll
from ui.approvals import page_approvals
from ui.records import page_history, page_refs
from ui.review import keep_inputs, page_desk

st.set_page_config(page_title="Invoice Payment Gate", page_icon=":material/receipt_long:", layout="wide")
design.apply()


def page_home():
    design.home(PAGE_DESK)


PAGE_DESK = st.Page(page_desk, title="Review Desk", icon=":material/receipt_long:", url_path="review-desk")
pages = [st.Page(page_home, title="Home", icon=":material/home:", default=True), PAGE_DESK,
         st.Page(page_approvals, title="Approvals", icon=":material/how_to_reg:", url_path="approvals"),
         st.Page(page_history, title="Past Reviews", icon=":material/history:", url_path="past-reviews"),
         st.Page(page_refs, title="Suppliers and POs", icon=":material/inventory_2:", url_path="suppliers-and-pos")]
nav = st.navigation(pages, position="hidden")
keep_inputs()   # runs on every page, so the intake choices survive a page change
design.top_nav(pages, nav)
visitor.remember()   # the private per-browser ID behind saved history
nav.run()
design.footer()
smooth_scroll.enable()
