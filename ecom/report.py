"""Write the results: a self-contained HTML page, a JSON file and a CSV with one row per user."""

from __future__ import annotations

import base64
import json
import re
from pathlib import Path

import pandas as pd

from .insights import SEGMENT_NAMES

WEB = Path(__file__).resolve().parent / "web"
LIVE_PAYLOAD = '{"live": true}'  # what index.html contains when the local server delivers it


def page(datasets: list[dict]) -> str:
    """The dashboard as one file: styles, fonts, scripts and results are all inside.

    ``datasets`` is a list of {"id", "result"}. The page needs no server and no network.
    """
    html = (WEB / "index.html").read_text(encoding="utf-8")
    html = re.sub(r'<link rel="stylesheet" href="([^"]+)">', lambda m: f"<style>{_styles(WEB / m[1])}</style>", html)
    html = re.sub(
        r'<script src="([^"]+)"></script>',
        lambda m: f"<script>{(WEB / m[1]).read_text(encoding='utf-8')}</script>",
        html,
    )
    # "<" is escaped so that text from the data can never close the script element.
    data = json.dumps({"live": False, "datasets": datasets}, ensure_ascii=False, separators=(",", ":"))
    return html.replace(LIVE_PAYLOAD, data.replace("<", "\\u003c"))


def _styles(path: Path) -> str:
    def embed(match: re.Match) -> str:
        font = base64.b64encode((path.parent / match[1]).read_bytes()).decode()
        return f"url(data:font/woff2;base64,{font})"

    return re.sub(r'url\("([^"]+\.woff2)"\)', embed, path.read_text(encoding="utf-8"))


def users_csv(users: pd.DataFrame) -> str:
    """One row per user, highest purchase score first."""
    table = pd.DataFrame(
        {
            "user_id": users["user_id"],
            "segment": users["segment"],
            "segment_zh": users["segment"].map(lambda key: SEGMENT_NAMES[key][0]),
            "purchase_score": users["score"].round(4) if "score" in users else None,
            "open_items": users["open_items"].astype("Int64") if "open_items" in users else None,
            "days_since_active": users["days_since_active"],
            "days_since_order": users["recency"].astype("Int64"),
            "orders": users["frequency"],
            "revenue": users["monetary"].round(2),
        }
    )
    return table.dropna(axis="columns", how="all").to_csv(index=False)


def write(folder: Path, datasets: list[dict], users: pd.DataFrame) -> list[Path]:
    """Save everything for the first dataset, and all datasets in the page."""
    folder.mkdir(parents=True, exist_ok=True)
    files = {
        "dashboard.html": page(datasets),
        "analysis.json": json.dumps(datasets[0]["result"], ensure_ascii=False, indent=1) + "\n",
    }
    for name, text in files.items():
        (folder / name).write_text(text, encoding="utf-8")
    # The byte order mark makes Excel show Chinese correctly.
    (folder / "users.csv").write_text(users_csv(users), encoding="utf-8-sig")
    return [folder / name for name in (*files, "users.csv")]
