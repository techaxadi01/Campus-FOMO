"""Shared CSS styling with Light (warm paper) and Dark (warm graphite) themes."""

from __future__ import annotations

import streamlit as st

_LIGHT_VARS = """
    :root {
        --cf-bg: #F7F6F2;
        --cf-surface: #FFFFFF;
        --cf-surface-2: #F0EEE8;
        --cf-border: #E4E2DC;
        --cf-text: #18181B;
        --cf-text-secondary: #3F3F46;
        --cf-muted: #52525B;
        --cf-accent: #18181B;
        --cf-accent-hover: #27272A;
        --cf-accent-text: #FAF9F6;
        --cf-mono-bg: #F1EFEA;
        --cf-ok-bg: #EAF4ED;
        --cf-ok-fg: #1F5132;
        --cf-ok-bd: #CBE3D3;
        --cf-warn-bg: #FAF2E1;
        --cf-warn-fg: #7A4B10;
        --cf-warn-bd: #EBDCB8;
        --cf-err-bg: #FBEAEA;
        --cf-err-fg: #842525;
        --cf-err-bd: #ECCACA;
        --cf-muted-bg: #EFECE6;
        --cf-muted-fg: #4B4B52;
        --cf-muted-bd: #DFDDD6;
    }
"""

_DARK_VARS = """
    :root {
        --cf-bg: #161615;
        --cf-surface: #1E1E1D;
        --cf-surface-2: #262624;
        --cf-border: #30302D;
        --cf-text: #ECEAE4;
        --cf-text-secondary: #C5C2BA;
        --cf-muted: #939088;
        --cf-accent: #E6E3DA;
        --cf-accent-hover: #D4D0C5;
        --cf-accent-text: #161615;
        --cf-mono-bg: #272725;
        --cf-ok-bg: #1B2720;
        --cf-ok-fg: #93B8A0;
        --cf-ok-bd: #2A3D32;
        --cf-warn-bg: #292217;
        --cf-warn-fg: #CCA05C;
        --cf-warn-bd: #3E3321;
        --cf-err-bg: #2A1B1C;
        --cf-err-fg: #CC8989;
        --cf-err-bd: #42292B;
        --cf-muted-bg: #252523;
        --cf-muted-fg: #A8A59E;
        --cf-muted-bd: #353532;
    }
"""

_BASE_CSS = """
    .stApp {
        background-color: var(--cf-bg);
        color: var(--cf-text);
    }
    section[data-testid="stSidebar"] {
        background-color: var(--cf-surface);
        border-right: 1px solid var(--cf-border);
    }
    section[data-testid="stSidebar"] * {
        color: var(--cf-text);
    }
    header[data-testid="stHeader"] {
        background: transparent !important;
    }
    .block-container {
        padding-top: 3.75rem;
        padding-bottom: 2.5rem;
        max-width: 1120px;
    }
    .stApp h1, .stApp h2, .stApp h3, .stApp h4,
    .stApp p, .stApp label, .stApp span, .stApp li,
    [data-testid="stMetricValue"], [data-testid="stMetricLabel"] {
        color: var(--cf-text);
    }
    .stApp [data-testid="stCaptionContainer"] p,
    .stApp [data-testid="stCaptionContainer"] {
        color: var(--cf-muted) !important;
    }
    [data-testid="stVerticalBlockBorderWrapper"],
    [data-testid="stExpander"] {
        background-color: var(--cf-surface);
        border-color: var(--cf-border) !important;
        border-radius: 8px;
    }
    [data-testid="stExpander"] summary,
    [data-testid="stExpander"] summary svg {
        color: var(--cf-text) !important;
        fill: var(--cf-text) !important;
    }
    [role="tablist"] {
        border-bottom-color: var(--cf-border) !important;
    }
    button[role="tab"] p {
        color: var(--cf-muted) !important;
    }
    button[role="tab"][aria-selected="true"] p {
        color: var(--cf-text) !important;
    }
    [data-testid="stAlert"] {
        background-color: var(--cf-surface-2) !important;
        border-color: var(--cf-border) !important;
    }
    .stTextInput input, .stTextArea textarea, .stNumberInput input,
    [data-baseweb="select"] > div {
        background-color: var(--cf-surface-2) !important;
        color: var(--cf-text) !important;
        border-color: var(--cf-border) !important;
    }
    [data-baseweb="popover"] ul, [data-baseweb="menu"] {
        background-color: var(--cf-surface) !important;
        color: var(--cf-text) !important;
        border: 1px solid var(--cf-border) !important;
    }
    [data-testid="stCodeBlock"] pre {
        background-color: var(--cf-surface-2) !important;
        border: 1px solid var(--cf-border) !important;
    }
    button[kind="secondary"] {
        background-color: var(--cf-surface-2) !important;
        color: var(--cf-text) !important;
        border: 1px solid var(--cf-border) !important;
    }
    button[kind="secondary"]:hover {
        border-color: var(--cf-muted) !important;
    }
    button[kind="primary"] {
        background-color: var(--cf-accent) !important;
        color: var(--cf-accent-text) !important;
        border: 1px solid var(--cf-accent) !important;
    }
    button[kind="primary"]:hover {
        background-color: var(--cf-accent-hover) !important;
        border-color: var(--cf-accent-hover) !important;
    }
    button[kind="primary"] p {
        color: var(--cf-accent-text) !important;
        font-weight: 600;
    }
    hr {
        border-color: var(--cf-border) !important;
    }
    .cf-nav-rule {
        border: none;
        border-top: 1px solid var(--cf-border);
        margin: 0.65rem 0 1.35rem 0;
    }
    .cf-title {
        font-size: 1.7rem;
        font-weight: 700;
        letter-spacing: -0.025em;
        color: var(--cf-text);
        margin: 0;
        line-height: 1.15;
    }
    .cf-subtitle {
        font-size: 0.88rem;
        color: var(--cf-muted);
        margin-top: 0.25rem;
    }
    .cf-user-pill {
        background: var(--cf-surface);
        border: 1px solid var(--cf-border);
        border-radius: 6px;
        padding: 0.38rem 0.75rem;
        font-size: 0.82rem;
        color: var(--cf-text);
    }
    .cf-card {
        background: var(--cf-surface);
        border: 1px solid var(--cf-border);
        border-radius: 8px;
        padding: 1.05rem 1.15rem;
        margin-bottom: 0.85rem;
    }
    .cf-card-title {
        font-size: 1.05rem;
        font-weight: 600;
        color: var(--cf-text);
        margin: 0 0 0.25rem 0;
    }
    .cf-meta {
        font-size: 0.82rem;
        color: var(--cf-muted);
        margin-bottom: 0.55rem;
    }
    .cf-desc {
        font-size: 0.9rem;
        color: var(--cf-text-secondary);
        line-height: 1.48;
    }
    .cf-detail {
        font-size: 0.88rem;
        color: var(--cf-text);
    }
    .cf-badge {
        display: inline-block;
        padding: 0.14rem 0.5rem;
        border-radius: 4px;
        font-size: 0.73rem;
        font-weight: 600;
        letter-spacing: 0.02em;
        text-transform: uppercase;
    }
    .cf-badge-ok { background: var(--cf-ok-bg); color: var(--cf-ok-fg); border: 1px solid var(--cf-ok-bd); }
    .cf-badge-warn { background: var(--cf-warn-bg); color: var(--cf-warn-fg); border: 1px solid var(--cf-warn-bd); }
    .cf-badge-err { background: var(--cf-err-bg); color: var(--cf-err-fg); border: 1px solid var(--cf-err-bd); }
    .cf-badge-muted { background: var(--cf-muted-bg); color: var(--cf-muted-fg); border: 1px solid var(--cf-muted-bd); }
    .cf-mono {
        font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
        font-size: 0.82rem;
        background: var(--cf-mono-bg);
        color: var(--cf-text);
        border: 1px solid var(--cf-border);
        padding: 0.12rem 0.38rem;
        border-radius: 4px;
    }
"""


def inject_styles(dark_mode: bool = False) -> None:
    palette = _DARK_VARS if dark_mode else _LIGHT_VARS
    st.markdown(f"<style>{palette}\n{_BASE_CSS}</style>", unsafe_allow_html=True)


def badge_html(label: str, tone: str = "muted") -> str:
    tone_cls = {
        "ok": "cf-badge-ok",
        "warn": "cf-badge-warn",
        "err": "cf-badge-err",
        "muted": "cf-badge-muted",
    }.get(tone, "cf-badge-muted")
    return f'<span class="cf-badge {tone_cls}">{label}</span>'
