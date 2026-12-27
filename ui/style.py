"""App-wide look: small CSS touches on top of the theme in .streamlit/config.toml.

`st-key-<name>` classes come from `st.container(key=...)`; see the layout helpers in `widgets`.
"""

import streamlit as st

STYLESHEET = """
<style>
[data-testid="stDecoration"] { display: none; }
[data-testid="stHeader"] { background: transparent; }
.block-container { padding-top: 2.5rem; max-width: 1180px; }
h1 { font-size: 1.9rem !important; padding: 0 !important; }
h3 { font-size: 1.1rem !important; }

/* Sidebar; it has no other place that names the app */
[data-testid="stSidebar"] { border-right: 1px solid #E6E8F2; }
[data-testid="stSidebarNav"]::before {
    content: "WorkMind AI"; display: block; padding: 0 1.5rem 0.75rem;
    font-size: 1.3rem; font-weight: 700; color: #4F46E5;
}
[data-testid="stSidebarNavLink"][aria-current="page"] { background: #EEF0FF; }
[data-testid="stSidebarNavLink"][aria-current="page"] span { color: #4338CA; }

/* Streamlit turns every email address into a link; here they are just information */
a[href^="mailto:"] { color: inherit !important; text-decoration: none; pointer-events: none; }

/* White surfaces on the grey page */
[data-testid="stForm"], [data-testid="stExpander"] details, [class*="st-key-figure_"],
[class*="st-key-list_"], [class*="st-key-panel_"] {
    background: #FFFFFF; border: 1px solid #E6E8F2; border-radius: 12px;
    box-shadow: 0 1px 2px rgba(31, 36, 55, 0.04);
}
[role="dialog"] { background: #FFFFFF; }
[role="dialog"] [data-testid="stForm"] { border: 0; padding: 0; box-shadow: none; }

/* Fields are white too, so they need an outline */
[data-testid="stTextInputRootElement"], [data-testid="stTextAreaRootElement"],
[data-testid="stDateInput"] [data-baseweb="input"], [data-baseweb="select"] > div,
[data-testid="stChatInput"] {
    border: 1px solid #D5D9E8 !important; border-radius: 8px;
}
[data-testid="stTextInputRootElement"]:focus-within, [data-baseweb="select"] > div:focus-within,
[data-testid="stTextAreaRootElement"]:focus-within, [data-testid="stChatInput"]:focus-within {
    border-color: #4F46E5 !important;
}
.stButton button, .stFormSubmitButton button, .stDownloadButton button,
[data-testid="stPopover"] button { border-radius: 8px; }

/* Figures: coloured only when the number asks for attention */
[class*="st-key-figure_"] { padding: 0.7rem 1rem; }
[data-testid="stMetricValue"] { font-size: 1.6rem; font-weight: 600; }
[class*="st-key-figure_red"] [data-testid="stMetricValue"] { color: #DC2626; }
[class*="st-key-figure_orange"] [data-testid="stMetricValue"] { color: #C2620A; }

/* List rows: a thin divider and a highlight instead of a box around every item */
[class*="st-key-list_"] { overflow: hidden; gap: 1rem; }
[class*="st-key-heading_"] { padding: 0.6rem 1rem 0; }
[class*="st-key-heading_"] p { font-size: 0.8rem; }
[class*="st-key-row_"] {
    border-top: 1px solid #EEF0F6; padding: 0.6rem 1rem;
    margin-top: -1rem;  /* cancels the gap Streamlit puts between elements */
}
[class*="st-key-list_"] > div:first-child [class*="st-key-row_"] { border-top: 0; margin-top: 0; }
[class*="st-key-row_"]:hover { background: #F8F9FD; }
[class*="st-key-row_"] [data-testid="stColumn"] .stVerticalBlock { gap: 0.1rem; }
[class*="st-key-row_"] :is(.stButton, [data-testid="stPopover"]) button {
    min-height: 2rem; padding: 0.1rem 0.6rem;
}
/* A narrow column may wrap a button's label between words, never inside one ("Manag-e") */
[class*="st-key-row_"] button p { overflow-wrap: normal; word-break: normal; }

/* Tight text: Streamlit's negative container margin only makes sense with its paragraph margin */
:is([class*="st-key-row_"], [class*="st-key-card_"], [class*="st-key-feed_"]) p {
    margin-bottom: 0;
}
:is([class*="st-key-row_"], [class*="st-key-card_"], [class*="st-key-feed_"])
    :is([data-testid="stMarkdownContainer"], [data-testid="stCaptionContainer"]) {
    margin-bottom: 0;
}
/* Streamlit sets fixed widths that ignore the padding added here, so content would spill out */
:is([class*="st-key-row_"], [class*="st-key-heading_"]) [data-testid="stHorizontalBlock"],
:is([class*="st-key-board_"], [class*="st-key-panel_"], [class*="st-key-figure_"],
    [class*="st-key-feed_"])
    :is(.stVerticalBlock, .stElementContainer, .stMarkdown, .stButton, .stProgress, .stMetric) {
    width: 100% !important;
}

/* The empty part of a progress bar would be white on white */
[data-testid="stProgress"] [role="progressbar"] > div > div { background: #E3E6F1; }
[data-testid="stSidebarUserContent"] [data-testid="stCaptionContainer"] { margin-top: -0.75rem; }

/* A tertiary button is the clickable name of a task, project or person */
button[kind="tertiary"] {
    padding: 0 !important; min-height: 1.6rem !important; text-align: left;
}
button[kind="tertiary"] p { font-weight: 600; }

/* Horizontal radios look like a segmented control */
[role="radiogroup"][aria-label] { gap: 0.25rem; }
.stRadio [role="radiogroup"] { flex-wrap: wrap; }
.stRadio label[data-baseweb="radio"] {
    background: #FFFFFF; border: 1px solid #D5D9E8; border-radius: 8px;
    padding: 0.35rem 0.8rem; margin: 0;
}
.stRadio label[data-baseweb="radio"]:has(input:checked) {
    background: #EEF0FF; border-color: #4F46E5;
}
.stRadio label[data-baseweb="radio"] > div:first-child { display: none; }
.stRadio label[data-baseweb="radio"] > div:last-child { padding-left: 0; }

/* Cards */
[class*="st-key-panel_"] { padding: 1rem; gap: 0.5rem; }
[class*="st-key-panel_"]:hover { border-color: #C3C8E6; }
[class*="st-key-feed_"] { border-left: 3px solid #DFE2F5; padding-left: 0.8rem; gap: 0.1rem; }
[class*="st-key-board_"] { background: #ECEEF6; border-radius: 12px; padding: 0.8rem; }
[class*="st-key-card_"] {
    background: #FFFFFF; border: 1px solid #E6E8F2; border-radius: 10px;
    padding: 0.6rem 0.8rem; gap: 0.15rem;
}
[class*="st-key-card_"]:hover { border-color: #C3C8E6; }
</style>
"""


def apply() -> None:
    # Static CSS only: never put user text in an `unsafe_allow_html` block.
    st.markdown(STYLESHEET, unsafe_allow_html=True)
