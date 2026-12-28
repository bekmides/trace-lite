"""Автономный отчёт по делу и выгрузка его операций."""

from __future__ import annotations

import csv
from base64 import b64encode
from datetime import date
from html import escape
from io import StringIO

import pandas as pd
import plotly.graph_objects as go

from trace.config import DEFAULT
from trace.graph import case_figure
from trace.i18n import catalog, city, money, msg, t
from trace.models import Analysis, Case
from trace.score import level_of

TX_COLUMNS = ("id", "datetime", "from", "to", "amount", "channel", "city", "score")
CSV_COLUMNS = (*TX_COLUMNS, "reasons")
ACCOUNT_COLUMNS = ("account", "role", "received", "sent")


def _rows(analysis: Analysis, case: Case) -> pd.DataFrame:
    """Сопоставляет операции с результатами анализа в порядке маршрута."""
    rows = analysis.df.set_index("transaction_id", drop=False).loc[case.tx_ids].copy()
    fields = ["risk_score", "level", "reasons"]
    rows[fields] = analysis.tx_scores.set_index("transaction_id")[fields]
    return rows


def _transactions(rows: pd.DataFrame, lang: str) -> list[tuple[str, ...]]:
    """Готовит одинаковые значения для таблицы отчёта и CSV."""
    result = []
    for row in rows.itertuples(index=False):
        key = f"channel.{row.channel}"
        channel = t(key, lang) if key in catalog(lang) else str(row.channel)
        result.append((
            str(row.transaction_id), f"{row.timestamp:%d.%m.%Y %H:%M:%S}",
            str(row.sender_account), str(row.receiver_account), money(row.amount, lang),
            channel, city(str(row.city), lang), str(row.risk_score),
        ))
    return result


def _accounts(rows: pd.DataFrame, case: Case, lang: str) -> list[tuple[str, ...]]:
    """Показывает роли и обороты счетов только внутри выбранного дела."""
    received = rows.groupby("receiver_account").amount.sum()
    sent = rows.groupby("sender_account").amount.sum()
    return [
        (str(account), t(f"role.{role}", lang),
         money(received.get(account, 0), lang), money(sent.get(account, 0), lang))
        for account, role in case.roles.items()
    ]


def _headers(columns: tuple[str, ...], lang: str) -> list[str]:
    """Переводит заголовки колонок."""
    return [t(f"col.{key}", lang) for key in columns]


def _csv_cell(value: str) -> str:
    """Не даёт табличному редактору принять текст из файла за формулу."""
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value


def _csv(rows: pd.DataFrame, transactions: list[tuple[str, ...]], lang: str) -> bytes:
    """Записывает таблицу с меткой UTF-8 для Excel."""
    output = StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(_headers(CSV_COLUMNS, lang))
    for values, reasons in zip(transactions, rows.reasons, strict=True):
        explanation = " • ".join(msg(reason, lang) for reason in reasons)
        writer.writerow([_csv_cell(value) for value in (*values, explanation)])
    return output.getvalue().encode("utf-8-sig")


def case_csv(analysis: Analysis, case: Case, lang: str) -> bytes:
    """Возвращает операции дела с баллами и причинами из анализа на выбранном языке."""
    rows = _rows(analysis, case)
    return _csv(rows, _transactions(rows, lang), lang)


def _table(columns: tuple[str, ...], rows: list[tuple[str, ...]], lang: str) -> str:
    """Экранирует все значения при сборке таблицы."""
    numeric = {"received", "sent", "amount", "score"}
    styles = [' class="number"' if key in numeric else "" for key in columns]
    head = "".join(f'<th scope="col"{style}>{escape(label)}</th>'
                   for style, label in zip(styles, _headers(columns, lang)))
    body = []
    for row in rows:
        cells = "".join(f"<td{style}>{escape(value)}</td>" for style, value in zip(styles, row))
        body.append(f"<tr>{cells}</tr>")
    return (f'<div class="scroll"><table><thead><tr>{head}</tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table></div>')


def _summary(case: Case, level_code: str, lang: str) -> str:
    """Объясняет готовый балл и приводит возможную обычную причину."""
    info = t("cases.info", lang, id=case.id, day=case.start_time, amount=case.amount)
    scheme = t(f"scheme.{case.scheme}", lang)
    score = t("cases.score", lang, score=case.score)
    level = t(f"level.{level_code}", lang)
    reasons = "".join(f"<li>{escape(msg(item, lang))}</li>" for item in case.reasons)
    return f"""
    <header><div><strong>{t("app.name", lang)}</strong>
    <h1>{escape(scheme)}</h1>{escape(info)}</div>
    <div class="risk"><b>{escape(score)}</b>{escape(level)}</div></header>
    <section><div><h2>{t("cases.why", lang)}</h2><ul>{reasons}</ul></div>
    <div><h2>{t("cases.ordinary", lang)}</h2>{escape(msg(case.innocent, lang))}</div></section>
    <aside>{t("cases.start", lang)} <b>{escape(str(case.start_account))}</b></aside>"""


def _edge(line: go.Scatter, scale: float) -> str:
    """Переносит ломаную перевода из координат Plotly в SVG с осью Y вниз."""
    points = " ".join(f"{x:.2f},{-y * scale:.2f}" for x, y in zip(line.x, line.y))
    return (f'<polyline points="{points}" fill="none" stroke="{line.line.color}" '
            f'stroke-width="{line.line.width}" marker-end="url(#arrow)">'
            f'<title>{escape(str(line.name))}</title></polyline>')


def _nodes(nodes: go.Scatter, scale: float) -> str:
    """Сохраняет цвета и полные подписи узлов, включая стартовый счёт."""
    marker = nodes.marker
    radius = marker.size / 2
    result = []
    for i, (x, y, account) in enumerate(zip(nodes.x, nodes.y, nodes.text)):
        cy = -y * scale
        result.append(
            f'<ellipse cx="{x}" cy="{cy}" rx="{radius}" ry="{radius * scale}" fill="{marker.color[i]}" '
            f'stroke="{marker.line.color[i]}" stroke-width="{marker.line.width[i]}"/>'
            f'<text x="{x}" y="{cy}" fill="{nodes.textfont.color[i]}">{escape(str(account))}</text>'
        )
    return "".join(result)


def _label(annotation: go.layout.Annotation, scale: float) -> str:
    """Переносит жирность и разрывы строк без вставки разметки из подписей."""
    # У высокого графа роли уже перечислены в соседней таблице.
    if scale < 1 and not annotation.hovertext and not annotation.text.startswith("<b>"):
        return ""
    lines = annotation.text.split("<br>")
    color = annotation.font.color or "currentColor"
    result = []
    for i, line in enumerate(lines):
        y = -annotation.y * scale + (i - (len(lines) - 1) / 2) * 17
        weight = "bold" if line.startswith("<b>") else "normal"
        text = escape(line.removeprefix("<b>").removesuffix("</b>"))
        result.append(f'<text class="label" x="{annotation.x}" y="{y}" fill="{color}" '
                      f'font-weight="{weight}">{text}</text>')
    return "".join(result)


def _route(analysis: Analysis, case: Case, rows: pd.DataFrame, lang: str) -> str:
    """Встраивает граф дела без скриптов и внешних ресурсов для автономной печати."""
    fig = case_figure(analysis, case, lang)
    left, right = fig.layout.xaxis.range
    bottom, top = fig.layout.yaxis.range
    width, height = right - left, top - bottom
    # Сжимаем по вертикали только координаты, сохраняя высоту букв.
    scale = min(1.0, width / height)
    edges = "".join(_edge(line, scale) for line in fig.data[:-1])
    labels = "".join(_label(item, scale) for item in fig.layout.annotations)
    scheme = t(f"scheme.{case.scheme}", lang)
    title = t("graph.case_title", lang, scheme=scheme, amount=case.amount)
    return f"""
    <div class="{'tall' if height > width else 'wide'}">
    <figure><figcaption>{t("graph.hint", lang)}</figcaption>
    <svg viewBox="{left} {-top * scale} {width} {height * scale}" role="img" aria-label="{escape(title)}">
      <defs><marker id="arrow" viewBox="0 0 10 10" refX="10" refY="5"
                    markerWidth="6" markerHeight="6" orient="auto">
        <path d="M0 0L10 5L0 10Z" fill="{fig.data[0].line.color}"/>
      </marker></defs>
      {edges}{_nodes(fig.data[-1], scale)}{labels}
    </svg></figure>
    <div><h2>{t("route.accounts", lang)}</h2>
    {_table(ACCOUNT_COLUMNS, _accounts(rows, case, lang), lang)}</div></div>"""


def case_html(analysis: Analysis, case: Case, note: str, lang: str) -> bytes:
    """Возвращает отчёт для чтения и печати без сети и запущенного приложения."""
    rows = _rows(analysis, case)
    transactions = _transactions(rows, lang)
    encoded = b64encode(_csv(rows, transactions, lang)).decode("ascii")
    # Сохраняем уровень из анализа, даже если пороги отличались от стандартных.
    levels = rows.loc[rows.risk_score == case.score, "level"]
    level = levels.iloc[0] if not levels.empty else level_of(case.score, DEFAULT)
    title = t("review.case_choice", lang, id=case.id, scheme=t(f"scheme.{case.scheme}", lang))
    note_block = (f'<h2>{t("route.note", lang)}</h2><p>{escape(note)}</p>'
                  if note.strip() else "")
    page = f"""<!DOCTYPE html>
    <html lang="{escape(lang)}"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>{escape(title)}</title><style>{_STYLE}</style></head>
    <body><main>{_summary(case, level, lang)}
    {_route(analysis, case, rows, lang)}
    <h2>{t("cases.rows", lang)}
    <a download="trace-{case.id}-{escape(lang)}.csv"
       href="data:text/csv;charset=utf-8;base64,{encoded}">↓ {t("data.csv", lang)}</a></h2>
    {_table(TX_COLUMNS, transactions, lang)}
    {note_block}<footer><span>{t("report.created", lang, day=date.today())}</span>
    <b>{t("report.disclaimer", lang)}</b></footer>
    </main></body></html>"""
    return page.encode("utf-8")


_STYLE = """
body {margin:0; background:#f3f6f9; color:#1b2733; font:15px/1.5 system-ui,sans-serif}
main {max-width:1040px; margin:2rem auto; padding:clamp(16px,4vw,48px); background:white;
      border-top:5px solid #1d56a8; overflow-wrap:anywhere; font-variant-numeric:tabular-nums}
header,section {display:flex; justify-content:space-between; gap:2rem}
section>div {flex:1; text-wrap:pretty}
section>div:first-child {flex:1.25}
strong,a {color:#1d56a8}
h1 {font-size:2em; line-height:1.2; margin:.3em 0}
h2 {margin:1.4em 0 .5em; font-size:1.15em; break-after:avoid}
.risk {color:#963e0b; text-align:right}
.risk b {display:block; font-size:1.6em}
ul,p {margin:0}
ul {padding-left:1.2em}
p {white-space:pre-wrap}
aside {margin-top:1.3em; padding:.7em 1em; border-left:3px solid #1d56a8; background:#eaf2fc}
figure {margin:1em 0 0}
figcaption {font-size:.9em; color:#45576b}
svg {display:block; width:100%; max-height:680px; font:13px Arial,sans-serif;
     text-anchor:middle; dominant-baseline:central}
.label {paint-order:stroke; stroke:white; stroke-width:5px; stroke-linejoin:round}
.tall {display:grid; grid-template-columns:46% minmax(0,1fr); gap:1em}
.tall svg {max-height:none; font-size:16px}
a {float:right; font-size:.85em; text-underline-offset:3px}
.scroll {overflow-x:auto}
table {border-collapse:collapse; width:100%; font-size:.91em}
th,td {padding:.55em; border-bottom:1px solid #dfe5eb; text-align:left; overflow-wrap:normal}
th {background:#f3f6f9; color:#45576b}
.number {white-space:nowrap; text-align:right}
footer {display:flex; flex-wrap:wrap; justify-content:space-between; gap:.6em;
        margin-top:1.5em; border-top:1px solid #b5c6d6; padding-top:.8em;
        color:#45576b; font-size:.9em}
@media screen and (max-width:900px) {
  .tall {display:block} svg {min-width:650px} figure {overflow-x:auto}
  .tall svg {min-width:460px}
}
@media screen and (max-width:680px) {
  main {margin:0} header,section {display:block} .risk {text-align:left; margin-top:1em}
}
@page {size:A4; margin:10mm}
@media print {
  body {font:9pt/1.25 Arial,sans-serif; background:white}
  main {margin:0; padding:0; border:0} header,section {gap:1.5em}
  h1 {font-size:1.65em; margin:.15em 0} h2 {margin:.75em 0 .3em}
  aside {margin-top:.7em; padding:.35em .7em}
  figure,footer {margin-top:.7em} svg,.tall svg {max-height:95mm}
  a {display:none} .scroll {overflow:visible} tr,aside,figure {break-inside:avoid}
  th,td {padding:.22em .35em; overflow-wrap:anywhere} table {font-size:8pt}
  .tall th,.tall td {padding:.28em .25em}
  .tall td:first-child {white-space:nowrap}
}
"""
