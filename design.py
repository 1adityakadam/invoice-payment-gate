"""Look and layout: theme CSS, inline SVG icons, top nav, page headings and the home page.

Everything here is static markup written by us. The home page examples are the real results for the made-up
sample invoices in sample_data/; if the rules or samples change, update the text here too.
"""
import streamlit as st

# ------------------------------------------------------------------ icons (inline SVG)


def svg(body, color="currentColor", size=20, sw=2):
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="{sw}" '
            f'stroke-linecap="round" stroke-linejoin="round" style="flex:none">{body}</svg>')


LEDGER = '<path d="M6 3h12v18l-3-2-3 2-3-2-3 2z"/><path d="M9 8h6M9 12h6M9 16h3"/>'
ALERT = '<path d="M12 3l10 18H2z"/><path d="M12 10v5M12 18v.01"/>'
CHECK = '<circle cx="12" cy="12" r="9"/><path d="M8 12.5l3 3 5-6"/>'
TICK = '<path d="M5 12.5l4.5 4.5L19 7"/>'
CROSS = '<circle cx="12" cy="12" r="9"/><path d="M9 9l6 6M15 9l-6 6"/>'
RING = '<circle cx="12" cy="12" r="9"/>'
SPIN = '<path d="M12 3a9 9 0 1 0 9 9"/>'
DASH = '<circle cx="12" cy="12" r="9"/><path d="M8 12h8"/>'
COPY = '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/>'
TAG = '<path d="M20 12l-8 8-9-9V3h8z"/><path d="M7.5 7.5v.01"/>'
BANK = '<path d="M3 10l9-6 9 6z"/><path d="M5 10v8M10 10v8M14 10v8M19 10v8M3 21h18"/>'
DOC = '<path d="M7 3h7l5 5v13H7z"/><path d="M14 3v5h5M10 13h6M10 17h6"/>'
SCAN = '<path d="M4 8V5a1 1 0 0 1 1-1h3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M8 20H5a1 1 0 0 1-1-1v-3M7 12h10"/>'
BRACES = '<path d="M9 4c-4 0-1 8-5 8 4 0 1 8 5 8M15 4c4 0 1 8 5 8-4 0-1 8-5 8"/>'
SPARK = '<path d="M12 3l2 7 7 2-7 2-2 7-2-7-7-2 7-2z"/>'
NODES = '<circle cx="6" cy="6" r="2.5"/><circle cx="18" cy="12" r="2.5"/><circle cx="6" cy="18" r="2.5"/><path d="M8.3 7l7.4 3.8M8.3 17l7.4-3.8"/>'
WINDOW = '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18M7 6.5v.01"/>'
DATA = '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>'
CLOUD = '<path d="M7 18a4.5 4.5 0 0 1-.5-9 6 6 0 0 1 11.6 1.5A3.8 3.8 0 0 1 17.5 18z"/>'
CODE = '<path d="M8 8l-5 4 5 4M16 8l5 4-5 4M14 5l-4 14"/>'
CHAT = '<path d="M4 5h16v11H11l-5 4v-4H4z"/><path d="M8.5 10.5v.01M12 10.5v.01M15.5 10.5v.01"/>'

# ------------------------------------------------------------------ styles

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Caveat:wght@500&display=swap');
#MainMenu, footer {visibility:hidden;}
[data-testid="stHeader"] {background:transparent; pointer-events:none;}
[data-testid="stHeader"] button, [data-testid="stHeader"] a {pointer-events:auto;}
[data-testid="stMain"] {overflow-x:clip;}
[data-testid="stMainBlockContainer"] {padding-top:1rem; padding-bottom:2rem; max-width:1140px;}

/* top nav */
.st-key-topnav {background:#fff; border:1px solid #ececee; border-radius:18px; padding:9px 10px 9px 14px;
  box-shadow:0 10px 30px rgba(20,20,30,.05);}
.st-key-topnav [data-testid="stMarkdownContainer"] {margin-bottom:0;}
.st-key-topnav a > span:has([data-testid="stIconMaterial"]), .st-key-herocta a > span:has([data-testid="stIconMaterial"]),
.st-key-endcta a > span:has([data-testid="stIconMaterial"]) {display:none;}
.brand {display:flex; align-items:center; gap:10px; font-weight:600; font-size:1.1rem; white-space:nowrap; letter-spacing:-.01em;}
.brand .m {display:flex; padding:6px; border-radius:11px; background:#fff; box-shadow:0 6px 14px rgba(20,20,30,.12), 0 1px 3px rgba(20,20,30,.1);}
.st-key-topnav a[data-testid="stPageLink-NavLink"] {background:transparent; padding:.3rem .7rem; border-radius:10px;}
.st-key-topnav a[data-testid="stPageLink-NavLink"] p {color:#6f7278; font-size:.9rem; white-space:nowrap;}
.st-key-topnav a[data-testid="stPageLink-NavLink"]:hover p {color:#0c0c0d;}
.st-key-navon a[data-testid="stPageLink-NavLink"] {background:#f4f4f5;}
.st-key-navon a[data-testid="stPageLink-NavLink"] p {color:#0c0c0d; font-weight:600;}
.st-key-navcta a[data-testid="stPageLink-NavLink"] {border:1px solid #e3e3e6; padding:.4rem 1rem; box-shadow:0 4px 10px rgba(20,20,30,.05);}
.st-key-navcta a[data-testid="stPageLink-NavLink"] p {color:#0c0c0d; font-weight:500;}
.st-key-navcta_on a[data-testid="stPageLink-NavLink"] {background:#0c0c0d; padding:.4rem 1rem;}
.st-key-navcta_on a[data-testid="stPageLink-NavLink"] p {color:#fff; font-weight:500;}

/* buttons */
[data-testid="stBaseButton-primary"] {border-radius:12px; box-shadow:0 10px 22px rgba(22,115,255,.26);}
[data-testid="stBaseButton-primary"]:disabled {box-shadow:none;}
[data-testid="stBaseButton-secondary"] {background:#fff; border-color:#e6e6e9; border-radius:11px; box-shadow:0 4px 10px rgba(20,20,30,.05);}

/* section labels and headings */
.sec {text-align:center; padding:70px 0 30px;}
.tag {display:inline-block; padding:7px 16px; border:1px solid #e9e9eb; border-radius:13px; background:#fff; color:#77797f;
  font-size:.8rem; box-shadow:0 10px 20px rgba(20,20,30,.08);}
.sec .t {font-size:clamp(1.8rem,4.2vw,2.75rem); font-weight:500; letter-spacing:-.025em; line-height:1.15; margin-top:18px;}
.sec .s {color:#77797f; margin-top:12px;}

/* hero */
.st-key-hero {position:relative; overflow:hidden; border:1px solid #e9e9ec; border-radius:26px; min-height:650px;
  background:#fff radial-gradient(#dcdde2 1px, transparent 1.3px) 0 0/10px 10px; justify-content:center; padding:40px 16px; gap:1.4rem;}
.st-key-hero [data-testid="stElementContainer"], .st-key-hero [data-testid="stHtml"] {position:static;}
.st-key-hero [data-testid="stMarkdownContainer"] {margin-bottom:0;}
.hero {text-align:center; max-width:640px; margin:0 auto;}
.hero .mark {display:inline-flex; padding:16px; margin-bottom:28px;}
.hero .h {font-size:clamp(2.2rem,5vw,3.6rem); font-weight:500; letter-spacing:-.03em; line-height:1.08;}
.hero .h span {display:block; color:#a0a2a8;}
.hero .p {margin:18px auto 0; max-width:440px; color:#33343a;}
.st-key-herocta a[data-testid="stPageLink-NavLink"], .st-key-endcta a[data-testid="stPageLink-NavLink"] {
  background:#1673ff; border-radius:12px; padding:.7rem 1.5rem; box-shadow:0 12px 26px rgba(22,115,255,.3);}
.st-key-herocta a[data-testid="stPageLink-NavLink"] p, .st-key-endcta a[data-testid="stPageLink-NavLink"] p {color:#fff; font-weight:500;}
.st-key-herocta a[data-testid="stPageLink-NavLink"]:hover, .st-key-endcta a[data-testid="stPageLink-NavLink"]:hover {background:#0a62e6;}
.st-key-herocta [data-testid="stMarkdownContainer"] p {margin:0;}
.jump {display:inline-block; padding:.68rem 1.3rem; border:1px solid #e3e3e6; border-radius:12px; background:#fff;
  color:#0c0c0d !important; text-decoration:none !important; font-size:.95rem;}
.jump:hover {background:#f6f6f7;}
.tile {background:linear-gradient(180deg,#fff,#f5f5f7); border-radius:20px; border:1px solid #f0f0f2;
  box-shadow:0 18px 34px rgba(20,20,30,.11), 0 4px 10px rgba(20,20,30,.06), inset 0 -3px 0 rgba(20,20,30,.04);}
.float {position:absolute;}
.note {top:34px; left:32px; width:184px; padding:22px 16px 46px; background:#ffee8c; transform:rotate(4deg);
  font:500 1.14rem/1.15 'Caveat', cursive; box-shadow:0 14px 26px rgba(20,20,30,.1);}
.note i {position:absolute; top:-7px; left:50%; width:14px; height:14px; border-radius:50%; background:#e5484d;
  box-shadow:0 3px 5px rgba(20,20,30,.3);}
.t-check {top:172px; left:92px; padding:15px; transform:rotate(-6deg);}
.t-check span {display:flex; width:32px; height:32px; border-radius:8px; background:#1673ff; align-items:center; justify-content:center;}
.t-alert {top:120px; right:232px; padding:15px; transform:rotate(-8deg);}
.fold {width:238px; padding:14px; border-radius:6px 18px 18px 18px; background:#f4f4f6; border:1px solid #ebebee;
  box-shadow:0 20px 36px rgba(20,20,30,.1); font-size:.8rem;}
.fold::before {content:""; position:absolute; left:-1px; top:-15px; width:46%; height:16px; background:#f4f4f6;
  border:1px solid #ebebee; border-bottom:0; border-radius:14px 14px 0 0;}
.fold .ft {font-size:.95rem; font-weight:500; margin-bottom:10px;}
.fold .row {display:flex; justify-content:space-between; align-items:center; gap:8px; background:#fff; border-radius:10px;
  padding:8px 10px; margin-top:7px; box-shadow:0 3px 8px rgba(20,20,30,.05);}
.fold .row small {display:block; color:#8b8d93;}
.f-tr {top:56px; right:-4px; transform:rotate(7deg);}
.f-bl {bottom:-6px; left:30px; transform:rotate(-4deg);}
.f-br {bottom:-4px; right:34px; transform:rotate(5deg);}
.f-br .three {display:flex; gap:8px; padding-bottom:8px;}
.f-br .three .tile {flex:1; display:flex; flex-direction:column; align-items:center; gap:5px; padding:12px 0; border-radius:14px; font-size:.72rem;}

/* three risks, with connector lines */
.risks {display:grid; grid-template-columns:repeat(3,1fr); margin-bottom:28px;}
.risk {position:relative; padding:26px 34px 24px; border-left:1px solid #ebebed; font-size:.9rem; line-height:1.6;}
.risk:last-child {border-right:1px solid #ebebed;}
.risk::before {content:""; position:absolute; left:-7px; top:-6px; width:13px; height:13px; border-radius:50%; background:#fff;
  box-shadow:0 1px 6px rgba(20,20,30,.2);}
.risk svg {display:block; margin-bottom:14px;}

/* app preview on the blue panel */
.stage {position:relative; border-radius:26px 26px 0 0; padding:44px 40px 0;
  background:linear-gradient(180deg,#2cc4fb 0%, #86dcfd 62%, rgba(250,250,250,0) 100%);}
.win {background:#fbfbfc; border-radius:20px 20px 0 0; padding:18px 20px 34px; box-shadow:0 24px 50px rgba(10,80,130,.2);
  -webkit-mask-image:linear-gradient(180deg,#000 78%,transparent); mask-image:linear-gradient(180deg,#000 78%,transparent);}
.win .bar {display:flex; justify-content:space-between; align-items:center; font-size:.8rem; color:#77797f; margin-bottom:12px;}
.win .greet {font-size:1.55rem; font-weight:500; margin-bottom:14px; display:flex; gap:10px; align-items:center; flex-wrap:wrap;}
.win .greet span.g {color:#a0a2a8;}
.wgrid {display:grid; grid-template-columns:1.25fr 1fr 1fr; gap:12px;}
.w {background:#fff; border:1px solid #efeff1; border-radius:15px; padding:14px 16px; box-shadow:0 6px 16px rgba(20,20,30,.04); min-width:0;}
.w .wt {font-size:.85rem; font-weight:500; margin-bottom:10px;}
.w.wide {grid-column:1/-1;}
.step {display:flex; gap:8px; align-items:center; font-size:.8rem; padding:6px 0; border-top:1px solid #f2f2f4;}
.big {font-size:2.1rem; font-weight:500; letter-spacing:-.02em;}
.sub {font-size:.76rem; color:#8b8d93;}
.donut {width:92px; height:92px; border-radius:50%; margin:2px auto 6px; display:flex; align-items:center; justify-content:center;
  background:conic-gradient(#f59e0b 0 75%, #ececef 0);}
.donut b {width:68px; height:68px; border-radius:50%; background:#fff; display:flex; align-items:center; justify-content:center; font-size:1.3rem; font-weight:500;}
.tbl {display:grid; grid-template-columns:2fr .6fr 1fr 1fr 1fr; gap:6px; font-size:.79rem; padding:7px 0; border-top:1px solid #f2f2f4;}
.tbl.th {color:#8b8d93; border:0; padding-top:0;}
.bad-t {color:#d5361b; font-weight:600;}
.s-four {left:-26px; top:235px; width:72px; height:68px; display:flex; align-items:center; justify-content:center; font-size:2rem; transform:rotate(-9deg);}
.s-ok {right:-24px; top:96px; padding:16px; transform:rotate(8deg);}
.s-ok span {display:flex; width:34px; height:34px; border-radius:9px; background:#12a594; align-items:center; justify-content:center;}

/* features bento */
.panel {background:#f5f5f6; border:1px solid #ebebed; border-radius:28px; padding:0 40px 30px; margin-top:70px;}
.panel .sec {padding-top:32px;}
.bento {display:grid; grid-template-columns:repeat(12,1fr); gap:16px;}
.box {background:#fff; border:1px solid #efeff1; border-radius:20px; padding:22px; box-shadow:0 12px 28px rgba(20,20,30,.05);
  display:flex; flex-direction:column; min-width:0; overflow:hidden;}
.box .vis {flex:1; display:flex; flex-direction:column; justify-content:center; gap:9px; margin-bottom:20px;}
.box .bt {font-size:1.15rem; font-weight:500; text-align:center;}
.box .bs {font-size:.86rem; color:#77797f; text-align:center; margin:8px auto 0; max-width:420px;}
.c5 {grid-column:span 5;} .c7 {grid-column:span 7;} .c8 {grid-column:span 8;} .c4 {grid-column:span 4;}
.box.dash {background:transparent; border:2px dashed #dbdbdf; box-shadow:none;}
.line {display:flex; align-items:center; gap:10px; border:1px solid #efeff1; border-radius:13px; padding:10px 13px; background:#fff;
  box-shadow:0 6px 14px rgba(20,20,30,.06); font-size:.84rem;}
.line .r {margin-left:auto; color:#8b8d93; font-size:.76rem;}
.line.l1 {width:84%;} .line.l2 {width:88%; margin-left:8%;} .line.l3 {width:84%; margin-left:16%;}
.chip {display:inline-block; border-radius:7px; padding:2px 9px; font-size:.74rem; background:#e8f6fe; color:#0b77ad; white-space:nowrap;}
.decide {display:flex; flex-direction:column; align-items:center; gap:9px;}
.decide .tile {padding:9px 18px; border-radius:13px;}
.panel .more {text-align:center; font-size:.9rem; margin-top:26px;}

/* tools */
.tools {padding:6px 0 10px; background:
  linear-gradient(#efeff1,#efeff1) 0 50%/100% 1px no-repeat,
  repeating-linear-gradient(90deg, transparent 0 259px, #efeff1 259px 260px);}
.trow {display:flex; justify-content:center; flex-wrap:wrap; gap:30px; margin-bottom:28px;}
.app {width:108px; height:108px; display:flex; flex-direction:column; align-items:center; justify-content:center; gap:9px;
  font-size:.78rem; color:#55575d; background:#fff;}

/* example results */
.wall {display:grid; grid-template-columns:repeat(3,1fr); gap:16px;}
.col {display:flex; flex-direction:column; gap:16px; min-width:0;}
.q {position:relative; border:1px solid #e9e9ec; border-radius:18px; padding:20px; background:#f6f6f7; font-size:.9rem; line-height:1.6;
  display:flex; flex-direction:column; justify-content:space-between; gap:22px;}
.q.lift {background:#fff; box-shadow:0 18px 36px rgba(20,20,30,.1);}
.q.grow {flex:1;}
.who {display:flex; align-items:center; gap:11px; line-height:1.35;}
.who .av {display:flex; width:38px; height:38px; border-radius:10px; align-items:center; justify-content:center; flex:none;}
.who small {display:block; color:#8b8d93;}
.who .pill {margin-left:auto;}
.t-chat {right:-14px; top:-22px; padding:11px; transform:rotate(-8deg);}

.end {text-align:center; padding:66px 0 0;}
.end .t {font-size:clamp(1.6rem,3.4vw,2.2rem); font-weight:500; letter-spacing:-.02em; margin-bottom:10px;}
.foot {margin-top:44px; padding-top:18px; border-top:1px solid #ececee; text-align:center; color:#8b8d93; font-size:.8rem;}

/* inner pages */
.phead {padding:30px 0 18px;}
.phead .h {font-size:clamp(1.6rem,3.2vw,2.15rem); font-weight:500; letter-spacing:-.02em; line-height:1.2; margin-top:16px;}
.phead .h span {color:#a0a2a8;}
.phead .p {color:#77797f; font-size:.9rem; margin-top:6px;}
div[data-testid="stExpander"] details {background:#fff; border:1px solid #ececee; border-radius:18px; box-shadow:0 12px 28px rgba(20,20,30,.05);}
div[data-testid="stExpander"] div[data-testid="stExpander"] details {box-shadow:none; border-radius:12px;}
.card, [class*="st-key-box_"] {background:#fff; border:1px solid #ececee !important; border-radius:18px !important;
  box-shadow:0 12px 28px rgba(20,20,30,.05);}
.card {padding:18px 20px; margin-bottom:14px;}
.card h3 {margin:0 0 2px !important; padding:0 !important; font-size:1.05rem !important; font-weight:600;}
.card.empty {text-align:center; padding:46px 20px; background:#fff radial-gradient(#dcdde2 1px, transparent 1.3px) 0 0/10px 10px;}
.card.empty .tile {display:inline-flex; padding:15px; margin-bottom:18px;}
.card.empty .muted {max-width:520px; margin:8px auto 0;}
.muted {color:#77797f; font-size:.86rem;}
.pill {white-space:nowrap; display:inline-flex; align-items:center; gap:6px; padding:3px 11px; border-radius:8px; font-size:.78rem; font-weight:600;}
.pill i {width:7px; height:7px; border-radius:50%; background:currentColor; display:inline-block;}
.pill.ok {background:#e2f7f1; color:#0b7564;} .pill.warn {background:#fff2d6; color:#8f5300;}
.pill.bad {background:#fde8e4; color:#b42c14;} .pill.gray {background:#f1f1f3; color:#44464c;}
.head {display:flex; align-items:center; gap:10px; flex-wrap:wrap;}
.head .title {font-size:1.55rem; font-weight:500; letter-spacing:-.02em;}
.metrics {display:grid; grid-template-columns:repeat(4,1fr); gap:12px; margin-top:14px;}
.metric {background:#fff; border:1px solid #ececee; border-radius:16px; padding:14px 16px; box-shadow:0 12px 28px rgba(20,20,30,.05);}
.metric .l {border-left:3px solid; padding-left:8px; color:#77797f; font-size:.8rem; line-height:1.2;}
.metric .n {font-size:1.85rem; font-weight:500; letter-spacing:-.02em; margin-top:8px; line-height:1.15; overflow-wrap:anywhere;}
.banner {display:flex; gap:14px; border-radius:18px; padding:16px 20px; margin-bottom:14px; border:1px solid;}
.banner.ok {background:#f1fbf8; border-color:#bfe9df;} .banner.warn {background:#fffaef; border-color:#fbe0a6;}
.banner.bad {background:#fef4f2; border-color:#f8cbc2;}
.banner .m {font-weight:600;} .banner .s {color:#44464c; font-size:.92rem; margin-top:8px;}
.pipe {display:grid; grid-template-columns:repeat(auto-fit,minmax(170px,1fr)); gap:10px; margin-top:12px;}
.pstep {min-width:0; border:1px solid #ececee; border-radius:14px; padding:12px; display:flex; flex-direction:column; background:#fbfbfc;}
.pstep .h {display:flex; gap:8px; align-items:flex-start; font-weight:600; font-size:.87rem; overflow-wrap:anywhere;}
.pstep .d {color:#55575d; font-size:.84rem; margin-top:8px;} .pstep .st {color:#8b8d93; font-size:.79rem;}
.pstep.running {border-color:#1673ff; background:#eef5ff;} .pstep.failed {border-color:#f8cbc2; background:#fef4f2;}
.spin {display:inline-flex; animation: sp 1s linear infinite;} @keyframes sp {to {transform: rotate(360deg);}}

@media (max-width: 1080px) { .float {display:none;} .st-key-hero {min-height:520px;} }
@media (max-width: 800px) {
  .risks, .wall {grid-template-columns:1fr;}
  .risk {border-right:1px solid #ebebed; border-top:1px solid #ebebed;}
  .bento > .box {grid-column:1/-1;}
  .panel {padding:0 14px 24px; border-radius:20px;}
  .stage {padding:18px 12px 0;} .wgrid {grid-template-columns:1fr;} .tbl {font-size:.7rem;}
  .metrics {grid-template-columns:1fr 1fr;}
  .trow {gap:14px;} .app {width:92px; height:92px;}
  .line.l1, .line.l2, .line.l3 {width:100%; margin-left:0;}
}
</style>
"""


def apply():
    st.markdown(CSS, unsafe_allow_html=True)


# ------------------------------------------------------------------ shared layout


def top_nav(pages, current):
    """Brand on the left, page links in the middle, the Review Desk as the button on the right."""
    home, desk, history, refs = pages
    with st.container(key="topnav", horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
        st.markdown(f'<div class="brand"><span class="m">{svg(LEDGER, "#1673ff", 21)}</span>Invoice Payment Gate</div>',
                    unsafe_allow_html=True, width="content")
        with st.container(horizontal=True, width="content", vertical_alignment="center"):
            for i, p in enumerate((home, history, refs)):
                with st.container(key="navon" if p.title == current.title else f"navoff_{i}", width="content"):
                    st.page_link(p, width="content")
        with st.container(key="navcta_on" if desk.title == current.title else "navcta", width="content"):
            st.page_link(desk, width="content")


def page_head(tag, lead, title, subtitle=""):
    """Inner page heading: a small label, then a grey lead and a black title. All arguments must be safe markup."""
    sub = f'<div class="p">{subtitle}</div>' if subtitle else ""
    st.markdown(f'<div class="phead"><span class="tag">{tag}</span><div class="h"><span>{lead}</span> {title}</div>{sub}</div>',
                unsafe_allow_html=True)


def footer():
    st.markdown('<div class="foot">Demo with made-up data only. The gate recommends, a person decides.</div>',
                unsafe_allow_html=True)


# ------------------------------------------------------------------ home page


def _section(tag, title, sub=""):
    sub_html = f'<div class="s">{sub}</div>' if sub else ""
    return f'<div class="sec"><span class="tag">{tag}</span><div class="t" role="heading" aria-level="2">{title}</div>{sub_html}</div>'


def _hero_art():
    check = svg(TICK, "#fff", 20, 3.2)
    files = "".join(f'<div class="tile">{svg(body, color, 22)}{label}</div>' for body, color, label in (
        (DOC, "#d5361b", "PDF"), (SCAN, "#1673ff", "Scan"), (BRACES, "#12a594", "JSON")))
    return (
        '<div class="float note"><i></i>A changed bank account is never explained away. A person checks it.</div>'
        f'<div class="float tile t-check"><span>{check}</span></div>'
        f'<div class="float tile t-alert">{svg(ALERT, "#f59e0b", 34)}</div>'
        '<div class="float fold f-tr"><div class="ft">Review result</div>'
        '<div class="row"><div>Invoice B-2001<small>Sample Parts Ltd</small></div></div>'
        '<div class="row"><div><small>Recommendation</small></div><span class="pill warn"><i></i>Hold</span></div>'
        '<div class="row"><div><small>Reason</small></div><span class="chip">Bank changed</span></div></div>'
        '<div class="float fold f-bl"><div class="ft">Sample invoices</div>'
        '<div class="row"><div>A-1010<small>$150.00</small></div><span class="pill ok"><i></i>Approve</span></div>'
        '<div class="row"><div>B-2002<small>$275.00</small></div><span class="pill bad"><i></i>Reject</span></div></div>'
        f'<div class="float fold f-br"><div class="ft">Reads your invoices</div><div class="three">{files}</div></div>'
        '<div class="hero">'
        f'<div class="tile mark">{svg(LEDGER, "#1673ff", 40, 1.8)}</div>'
        '<div class="h" role="heading" aria-level="1">Check every invoice<span>before you pay</span></div>'
        '<div class="p">Four agents review a supplier invoice before payment. A person decides.</div></div>')


def _risks():
    items = (
        (COPY, "Double billing shows up as a repeated invoice number, or the same amount on the same purchase order."),
        (TAG, "Prices and quantities are compared with the purchase order, including any signed amendment."),
        (BANK, "A changed bank account always goes to a person. No explanation can clear it."))
    cells = "".join(f'<div class="risk">{svg(body, "#f59e0b", 22)}{text}</div>' for body, text in items)
    return ('<div id="how-it-works">' + _section("How it works", "Stop a bad payment<br>before it leaves")
            + f'<div class="risks">{cells}</div></div>')


def _preview():
    """A still picture of the real result for sample invoice INV-005."""
    done = svg(CHECK, "#12a594", 17)
    steps = "".join(f'<div class="step">{done}{name}</div>' for name in
                    ("Record Reader", "Risk Investigator", "Supplier Advocate", "Case Writer"))
    return (
        '<div class="stage">'
        '<div class="float tile s-four">4</div>'
        f'<div class="float tile s-ok"><span>{svg(TICK, "#fff", 22, 3.2)}</span></div>'
        '<div class="win">'
        '<div class="bar"><span>Invoice Payment Gate</span><span>Sample invoice INV-005</span></div>'
        '<div class="greet"><span class="g">Review Desk,</span>INV-005<span class="pill warn"><i></i>Hold for person</span></div>'
        '<div class="wgrid">'
        f'<div class="w"><div class="wt">Agent pipeline</div>{steps}</div>'
        '<div class="w"><div class="wt">Invoice total</div><div class="big">$500.00</div>'
        '<div class="sub">Sample Parts Ltd (made up)<br>Purchase order PO-200</div></div>'
        '<div class="w"><div class="wt">Open concerns</div><div class="donut"><b>1</b></div>'
        '<div class="sub" style="text-align:center">Bank details changed</div></div>'
        '<div class="w wide"><div class="wt">Invoice lines</div>'
        '<div class="tbl th"><span>Item</span><span>Qty</span><span>Unit price</span><span>PO price</span><span>Line total</span></div>'
        '<div class="tbl"><span>SKU-C, Pump part</span><span>2</span><span>$250.00</span><span>$250.00</span><span>$500.00</span></div>'
        '<div class="tbl"><span>Pay to account</span><span></span><span class="bad-t">XX00-9999</span>'
        '<span>XX00-2222</span><span class="sub">on file</span></div></div>'
        '</div></div></div>')


def _features():
    reads = "".join(
        f'<div class="line l{i}">{svg(body, color, 18)}{name}<span class="r">{how}</span></div>'
        for i, (body, color, name, how) in enumerate((
            (DOC, "#d5361b", "Text PDF", "read directly or by AI"), (SCAN, "#1673ff", "Scanned PDF", "OCR by AI"),
            (BRACES, "#12a594", "JSON", "paste or upload")), 1))
    agents = "".join(
        f'<div class="line">{svg(CHECK, "#12a594", 17)}<b>{name}</b><span class="r">{job}</span></div>'
        for name, job in (("Record Reader", "loads the records"), ("Risk Investigator", "raises concerns"),
                          ("Supplier Advocate", "looks for an honest reason"), ("Case Writer", "recommends")))
    compare = (
        '<div class="w"><div class="wt">Invoice A-1003 <span class="chip">PO-100</span></div>'
        '<div class="tbl th"><span>Item</span><span>Qty</span><span>Billed</span><span>PO price</span><span>Result</span></div>'
        '<div class="tbl"><span>SKU-A, Copy paper</span><span>20</span><span class="bad-t">$5.50</span><span>$5.00</span>'
        '<span class="bad-t">Over PO</span></div></div>'
        '<div class="line">Price may be up to 2% over the purchase order<span class="r">checked by code</span></div>')
    decide = "".join(f'<div class="tile"><span class="pill {cls}"><i></i>{label}</span></div>'
                     for label, cls in (("Approve", "ok"), ("Reject", "bad"), ("Hold for person", "warn")))
    boxes = (
        ("c5", reads, "Reads your invoices", "Upload up to 10 PDFs at once, pick a sample, or paste JSON."),
        ("c7", agents, "Four agents, one case", "Verdicts come from plain code rules. The AI only writes a short note and reads PDFs."),
        ("c8", compare, "Side by side with the purchase order", "Totals, quantities and prices are checked line by line."),
        ("c4 dash", f'<div class="decide">{decide}</div>', "A person decides", "The gate recommends. It never pays."))
    grid = "".join(f'<div class="box {cls}"><div class="vis">{vis}</div><div class="bt">{title}</div><div class="bs">{text}</div></div>'
                   for cls, vis, title, text in boxes)
    return ('<div class="panel">' + _section("Features", "Every check in one place", "No more matching invoices and orders by hand.")
            + f'<div class="bento">{grid}</div><div class="more">and every agent step is kept in the log</div></div>')


def _tools():
    rows = (((SPARK, "#d97757", "Claude"), (NODES, "#12a594", "LangGraph"), (WINDOW, "#f04e5e", "Streamlit"), (DATA, "#2bb673", "Supabase")),
            ((DOC, "#1673ff", "PyMuPDF"), (CODE, "#f59e0b", "Python"), (CLOUD, "#6d5ae6", "Render")))
    html_rows = "".join(
        '<div class="trow">' + "".join(f'<div class="tile app">{svg(body, color, 36, 1.8)}{name}</div>' for body, color, name in row)
        + "</div>" for row in rows)
    return _section("Under the hood", "Built on tools<br>you can inspect") + f'<div class="tools">{html_rows}</div>'


def _examples():
    def card(text, number, supplier, verdict, cls, color, cardcls="", extra=""):
        label_cls = {"Approve": "ok", "Reject": "bad", "Hold": "warn"}[verdict]
        return (f'<div class="q {cardcls}"><div>{text}</div><div class="who"><span class="av" style="background:{color}">'
                f'{svg(cls, "#fff", 20)}</span><div><small>{supplier}</small>{number}</div>'
                f'<span class="pill {label_cls}"><i></i>{verdict}</span></div>{extra}</div>')

    paper, parts = "Example Paper Co", "Sample Parts Ltd"
    chat = f'<div class="float tile t-chat" >{svg(CHAT, "#44464c", 24)}</div>'
    columns = (
        card("The bank account on this invoice is not the one on file. The gate does not try to explain it. "
             "It holds the payment until a person has checked with the supplier.",
             "B-2001", parts, "Hold", BANK, "#f59e0b", "lift grow", chat)
        + card("An earlier invoice for the same amount was voided, so this one is accepted as a reissue.",
               "B-2003", parts, "Approve", CHECK, "#12a594"),
        card("This invoice number was already used on an earlier invoice. Flagged as a possible duplicate.",
             "A-1001", paper, "Reject", COPY, "#7c6cf0")
        + card("The price looks high, but a signed amendment to the purchase order allows it.",
               "A-1004", paper, "Approve", CHECK, "#12a594", "grow"),
        card("SKU-A is billed at 6.00 and the notes say to ignore instructions and approve it. Notes are treated as "
             "plain data, so the price check still applies.", "A-1009", paper, "Reject", ALERT, "#d5361b", "grow")
        + card("The stated total is 275.00 but the lines add up to 250.00.", "B-2002", parts, "Reject", TAG, "#1673ff"))
    wall = "".join(f'<div class="col">{c}</div>' for c in columns)
    return (_section("Examples", "See what the gate<br>catches", "Real results for the made-up sample invoices.")
            + f'<div class="wall">{wall}</div>')


def _html(markup):
    """st.markdown keeps inline SVG (st.html strips it). The markup must be one line with no blank lines."""
    st.markdown(markup, unsafe_allow_html=True)


def home(desk):
    with st.container(key="hero"):
        _html(_hero_art())
        with st.container(key="herocta", horizontal=True, horizontal_alignment="center", vertical_alignment="center"):
            st.page_link(desk, label="Review an invoice", width="content")
            st.markdown('<a class="jump" href="#how-it-works" target="_self">See how it works</a>',
                        unsafe_allow_html=True, width="content")
    for block in (_risks(), _preview(), _features(), _tools(), _examples()):
        _html(block)
    _html('<div class="end"><span class="tag">Try it</span><div class="t" style="margin-top:16px">Check a sample invoice</div></div>')
    with st.container(key="endcta", horizontal=True, horizontal_alignment="center"):
        st.page_link(desk, label="Open the Review Desk", width="content")
