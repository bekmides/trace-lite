"""Оформление TRACE Lite и локальный шрифт с казахской кириллицей."""

from base64 import b64encode
from functools import lru_cache
from pathlib import Path

import streamlit as st


@lru_cache(maxsize=1)
def font_data() -> str:
    """Готовит шрифт без сетевого запроса из браузера."""
    return b64encode(Path(__file__).with_name("GolosText.ttf").read_bytes()).decode("ascii")


def apply() -> None:
    """Подключает общие стили и раскладку трёх разделов."""
    st.html("<style>" + CSS.replace("__FONT__", font_data()) + "</style>")


CSS = """
@font-face {
    font-family: "Golos Text";
    src: url(data:font/ttf;base64,__FONT__) format("truetype");
    font-weight: 400 900;
    font-display: swap;
}
:root {
    --ink: #1B2733; --muted: #5A6878; --blue: #1D56A8; --risk: #A8430A;
    --bg: #F3F6F9; --light: #EAF2FC; --line: #DFE5EB; --pill: #EDF1F5;
}
header[data-testid="stHeader"], #MainMenu, footer, [data-testid="stToolbar"],
[data-testid="stSkillsNudge"] { display: none !important; }
[data-testid="stDecoration"], [data-testid="stAppDeployButton"] { display: none; }
.stApp, .stApp :where(p, h1, h2, button, label, textarea, table, [data-testid="stHtml"]) {
    font-family: "Golos Text", system-ui, sans-serif;
    font-size: 15px; line-height: 1.45;
}
.stApp { color: var(--ink); background: var(--bg); }
.stMainBlockContainer { max-width: none; padding: 0 0 34px; }
.stMainBlockContainer > [data-testid="stVerticalBlock"] { gap: 0; }
.stApp h1, .stApp h2 { color: var(--ink); padding: 0; margin: 0; line-height: 1.24; }
.stApp h1 { font-size: 28px; font-weight: 750; }
.stApp h2 { font-size: 18px; font-weight: 700; }
.muted, .disclaimer { color: var(--muted); }
h1 + .muted { margin-top: 5px; }
.risk { color: var(--risk); font-weight: 600; }
.stElementContainer:has(> :is(.stButton,.stDownloadButton)) { width: 100%; }
.stApp button p { font-size: 15px; }
.stApp button, .stApp button p { font-weight: 600; white-space: normal; overflow-wrap: anywhere; }
.stApp button { border-radius: 8px; height: auto; box-shadow: none !important; }
.stApp :is(.stButton, .stDownloadButton) button,
.stApp [data-testid="stFileUploaderDropzone"] button {
    min-height: 45px; padding: 9px 18px; border: 1px solid #C5CDD5;
    background: white; color: var(--ink);
}
.stApp .stButton button[kind="primary"] {
    background: var(--blue); color: white; border-color: transparent;
}
.stApp .stButton button:hover, .stApp .stDownloadButton button:hover {
    border-color: var(--blue); filter: brightness(.96);
}
.stApp button:focus-visible { outline: 2px solid var(--blue); outline-offset: 2px; }
.stApp :is(.stButton, .stDownloadButton), .stApp :is(.stButton, .stDownloadButton) button {
    width: 100%;
}
[data-testid="stLayoutWrapper"]:has(> .st-key-topbar) {
    position: sticky; top: 0; z-index: 50;
}
.st-key-topbar {
    background: white; padding: 12px 26px; border-bottom: 1px solid var(--line);
}
.st-key-topbar [data-testid="stHorizontalBlock"] { gap: 5px; flex-wrap: nowrap; }
.st-key-topbar .stHorizontalBlock:has(.brand) {
    display: grid; grid-template-columns: auto 280px 1fr 114px; gap: 30px; align-items: center;
}
.st-key-topbar .stColumn { min-width: 0; }
.st-key-topbar .stHorizontalBlock:has(.brand) > .stColumn { width: 100%; }
.st-key-topbar .stHorizontalBlock:not(:has(.brand)) > .stColumn { flex: 1 1 auto; }
.brand { font-size: 18px; font-weight: 750; white-space: nowrap; }
.disclaimer { font-size: 13px; text-align: right; }
:is(.st-key-topbar, .st-key-accounts) .stButton button {
    background: var(--pill); border: none; min-height: 42px; padding: 8px 8px;
}
.st-key-topbar .stHorizontalBlock:has(.brand) > :last-child {
    background: var(--pill); border-radius: 9px; padding: 2px;
}
.st-key-topbar [class*="st-key-lang_"] button p { font-size: 14px; }
.st-key-topbar [class*="st-key-lang_"] button[kind="primary"] {
    color: var(--blue); background: white;
}
.st-key-data_page, .st-key-empty {
    width: calc(100% - 52px); max-width: 1092px; margin: 34px auto 0; gap: 26px;
}
.st-key-data_page:has(.st-key-welcome) {
    max-width: 640px; min-height: calc(100dvh - 139px); justify-content: center;
}
.st-key-welcome {
    padding: 40px 48px; background: white; border-radius: 12px; gap: 26px;
}
.st-key-welcome .muted { margin-top: 10px; line-height: 1.55; }
.st-key-welcome h2 {
    padding-top: 22px; border-top: 1px solid var(--line); font-size: 16px;
}
.st-key-welcome ul {
    display: grid; grid-template-columns: 1fr 1fr; gap: 8px 20px; margin: 14px 0 0;
    padding-left: 18px; color: var(--muted); font-size: 14px; overflow-wrap: anywhere;
}
.st-key-welcome li { margin: 0; }
.st-key-welcome li::marker { color: var(--blue); }
.st-key-upload .stHorizontalBlock {
    display: grid; grid-template-columns: minmax(0,1fr) 195px 210px; align-items: center; gap: 10px;
}
.st-key-welcome .st-key-upload .stHorizontalBlock { grid-template-columns: 1fr 1fr; gap: 12px; }
.st-key-welcome .st-key-upload .stColumn:first-child { grid-column: auto; }
.st-key-upload [data-testid="stColumn"] { width: 100%; min-width: 0; }
.st-key-upload .stVerticalBlock { gap: 5px; }
.st-key-upload [data-testid="stFileUploaderDropzone"] {
    background: none; padding: 0; border: 0; min-height: 0; height: auto;
}
.st-key-upload [data-testid="stFileUploaderDropzone"] > span { width: 100%; }
.st-key-upload [data-testid="stFileUploaderDropzoneInstructions"] { display: none; }
.st-key-upload [data-testid="stFileUploaderDropzone"] button { width: 100%; }
/* Локализованная подпись поля поверх штатной кнопки выбора файла. */
.st-key-welcome [data-testid="stFileUploaderDropzone"][aria-label] { position: relative; }
.st-key-welcome [data-testid="stFileUploaderDropzone"][aria-label] button > div { opacity: 0; }
.st-key-welcome [data-testid="stFileUploaderDropzone"][aria-label]::after {
    content: attr(aria-label); position: absolute; inset: 0; pointer-events: none;
    display: grid; place-items: center; font-weight: 600; color: var(--ink);
}
.st-key-upload [data-testid="stFileUploaderFile"] { margin: 0; }
.st-key-demo_picker [data-testid="stFileChips"] > div:has([data-testid="stFileChip"]),
.st-key-demo_picker [data-testid="stFileUploaderFile"] { display: none; }
.st-key-demo_picker [data-testid="stFileChips"] > button { width: 100%; }
.st-key-summary, .st-key-preview, .st-key-daily_panel, .st-key-route, .st-key-account_panel {
    padding: 24px 26px; background: white; border-radius: 12px;
}
.totals { display: grid; grid-template-columns: repeat(4,1fr); gap: 18px; }
.totals > div { color: var(--muted); font-size: 13px; }
.totals strong {
    display: block; font-size: 26px; line-height: 1.3; color: var(--ink);
    margin-top: 4px; font-weight: 750; overflow-wrap: anywhere;
}
.totals div:last-child strong { color: var(--blue); font-size: 17px; font-weight: 600; }
.st-key-preview, .st-key-daily_panel { padding-top: 26px; gap: 12px; }
.st-key-show_cases, .st-key-to_data { width: fit-content !important; }
.table-scroll { overflow-x: auto; }
.stApp .table-scroll table { width: 100%; border-collapse: collapse; font-size: 14px; }
.stApp .table-scroll :is(td,th) {
    border: none; border-bottom: 1px solid var(--line); text-align: left;
    white-space: nowrap; padding: 10px 12px 10px 0; color: var(--ink);
}
.stApp .table-scroll th { font-weight: 400; color: var(--muted); font-size: 12px; }
.stApp .table-scroll tr:last-child td { border: none; }
.stApp .table-scroll tr > :nth-child(5) { text-align: right; padding-right: 24px; }
.st-key-cases_page .stHorizontalBlock:has(.st-key-details) { gap: 0; }
.st-key-review_tabs {
    flex-direction: row; gap: 6px; min-height: 51px; padding: 0 26px;
    background: white; border-bottom: 1px solid var(--line);
}
.st-key-review_tabs > .stElementContainer { width: auto; }
.st-key-review_tabs .stButton button {
    border: 0; border-bottom: 3px solid transparent; border-radius: 0;
    background: white; padding: 11px 15px; color: var(--muted); min-height: 50px;
}
.st-key-review_tabs .stButton button[kind="primary"] {
    background: white; color: var(--blue); border-bottom-color: var(--blue);
}
.st-key-review_grid {
    width: calc(100% - 52px); max-width: 1490px; margin: 24px auto 0;
    padding: 24px; border-radius: 12px; background: white; gap: 16px;
}
.st-key-review_grid :is(input, [data-baseweb="select"]) {
    font-family: "Golos Text", system-ui, sans-serif;
}
.grid-heading { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 6px; }
.grid-heading .muted { font-size: 14px; }
.st-key-tx_actions { max-width: 820px; }
.st-key-tx_actions .muted { margin-top: 4px; font-size: 13px; }
.st-key-neighbors_scroll, .st-key-group_scroll { overflow-x: auto; }
.st-key-group_scroll { flex-shrink: 0; }
.st-key-group_cases .stHorizontalBlock { justify-content: space-between; }
.st-key-group_cases .stColumn:last-child { max-width: 235px; }
:is(.st-key-neighbors_scroll, .st-key-group_scroll) > * { flex-shrink: 0; margin-inline: auto; }
@media(max-width: 820px) {
    .st-key-review_tabs { gap: 2px; padding: 0 10px; justify-content: space-evenly; }
    .st-key-review_tabs .stButton button { padding-inline: 8px; }
    .st-key-review_grid { width: calc(100% - 24px); padding: 16px; margin-top: 14px; }
}
.st-key-case_list { padding: 26px 18px 26px 26px; gap: 5px; }
.st-key-case_list h1, .st-key-account_panel h1 { font-size: 22px; }
.st-key-case_list .muted { margin-bottom: 12px; font-size: 13px; }
.st-key-case_list .stButton button {
    justify-content: flex-start; background: transparent; border-color: transparent;
    color: var(--muted); padding: 10px 14px;
}
.st-key-case_list .stButton button[kind="primary"] {
    background: white; border-color: #94AFCC; color: var(--muted);
}
.st-key-case_list button :is(div,span) { width: 100%; justify-content: flex-start; }
.st-key-case_list .stButton button p {
    position: relative; text-align: left; padding-left: 40px; font-size: 13px; font-weight: 400;
}
.st-key-case_list strong { color: var(--ink); font-size: 15px; font-weight: 600; }
.st-key-case_list strong:first-child { position: absolute; top: 7px; left: 0; color: var(--risk); font-size: 18px; }
.st-key-details { padding: 32px 38px; min-height: calc(100vh - 122px); background: white; gap: 24px; }
.case-head, .flow { display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.case-head .risk { text-align: right; font-size: 14px; font-weight: 400; }
.case-head strong { display: block; font-size: 28px; line-height: 1.2; font-weight: 750; }
.st-key-details h2 { font-size: 16px; }
.st-key-details h2 + div, .st-key-details ul { margin-top: 10px; }
.st-key-details ul { padding-left: 18px; margin-bottom: 0; }
.st-key-details li { margin-bottom: 5px; }
.st-key-start, .start-hint { background: var(--light); border-radius: 9px; padding: 14px 18px; }
.st-key-actions { max-width: 510px; }
.st-key-start .stHorizontalBlock { justify-content: space-between; }
.st-key-start .stColumn:last-child { max-width: 235px; }
.st-key-mark_check button[kind="primary"] { background: var(--risk) !important; }
.st-key-route_page { padding: 26px; }
.st-key-route_page .stHorizontalBlock:has(.st-key-route) { gap: 22px; }
.st-key-route, .st-key-account_panel { height: 100%; padding: 28px; gap: 18px; }
.st-key-route h1 { font-size: 24px; }
.st-key-account_panel { padding: 28px 24px; gap: 14px; }
.st-key-accounts { flex-direction: row; flex-wrap: wrap; gap: 6px; }
.st-key-accounts { margin-bottom: 14px; }
.st-key-accounts > * { width: auto !important; }
.st-key-account_panel textarea { min-height: 90px; }
.st-key-account_panel label p { font-weight: 600; }
.st-key-account_panel :is(.stButton, .stDownloadButton) button { padding-inline: 8px; }
.flow { flex-wrap: nowrap; }
.flow b { white-space: nowrap; }
.st-key-timeline { border-top: 1px solid var(--line); padding-top: 20px; }
.st-key-timeline [data-testid="stSliderTickBar"] { display: none; }
@media(min-width: 821px) {
    .stMainBlockContainer:has(.st-key-cases_page) { padding-bottom: 0; }
    .st-key-case_list, .st-key-details {
        max-height: calc(100dvh - 122px); overflow-y: auto; overflow-x: hidden;
    }
    .st-key-case_list > *, .st-key-details > * { flex-shrink: 0; }
}
@media(max-width: 1050px) {
    .st-key-topbar .stHorizontalBlock:has(.brand) { gap: 12px; }
    .totals { grid-template-columns: repeat(2,1fr); }
    .st-key-route_page { padding: 16px; }
    .st-key-account_panel, .st-key-details, .st-key-route { padding: 18px; }
    .flow { flex-wrap: wrap; gap: 4px; }
}
@media(max-width: 820px) {
    .st-key-topbar { padding: 12px 16px; }
    .st-key-topbar .stHorizontalBlock:has(.brand) { grid-template-columns: 1fr 114px; }
    .st-key-topbar .stHorizontalBlock:has(.brand) > :last-child { grid-area: 1 / 2; }
    .st-key-topbar .stHorizontalBlock:has(.brand) > :nth-child(2),
    .st-key-topbar .stHorizontalBlock:has(.brand) > :nth-child(3) { grid-column: 1 / -1; }
    .disclaimer { text-align: left; }
    .st-key-upload .stHorizontalBlock { grid-template-columns: 1fr 1fr; }
    .st-key-upload [data-testid="stColumn"]:first-child { grid-column: 1 / -1; }
    .st-key-data_page { width: calc(100% - 32px); margin-top: 22px; gap: 16px; }
    .st-key-data_page:has(.st-key-welcome) { min-height: calc(100dvh - 220px); }
    .st-key-welcome { padding: 28px 24px; gap: 20px; }
    .st-key-summary, .st-key-preview, .st-key-daily_panel { padding: 16px; }
    .totals strong { font-size: 20px; }
    .st-key-case_list { max-height: 42dvh; overflow-y: auto; }
    .st-key-case_list > * { flex-shrink: 0; }
    .st-key-details { min-height: 0; }
    .st-key-start .stColumn:last-child { max-width: none; }
    .st-key-route_page .stHorizontalBlock:has(.st-key-route),
    .st-key-cases_page .stHorizontalBlock:has(.st-key-details) { display: block; }
    .stHorizontalBlock:has(.st-key-route, .st-key-details) > .stColumn {
        width: 100%; margin-bottom: 12px;
    }
    .st-key-topbar .stColumn, .st-key-upload .stColumn { min-width: 0 !important; }
    .st-key-topbar .stHorizontalBlock:not(:has(.brand)) > .stColumn { flex: 1 1 0; }
    .st-key-topbar .stButton button { padding-inline: 3px; }
    .st-key-upload .stButton button { padding-inline: 6px; }
}
@media(max-width: 540px) {
    .st-key-welcome h1 { font-size: 23px; }
    .st-key-welcome ul, .st-key-welcome .st-key-upload .stHorizontalBlock {
        grid-template-columns: 1fr;
    }
}
"""
