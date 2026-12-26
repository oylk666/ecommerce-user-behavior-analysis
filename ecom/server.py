"""Local web server: the same dashboard, plus filters, upload and export.

It listens on 127.0.0.1 only. Uploaded files are analyzed in memory and never stored.
"""

from __future__ import annotations

import tempfile
import threading
from collections import OrderedDict
from pathlib import Path
from urllib.parse import urlsplit

import pandas as pd
from flask import Flask, Response, abort, jsonify, request

from . import report
from .config import Settings
from .ingest import DataError, QualityReport, load_events, subset
from .pipeline import analyze

LOCAL_HOSTS = {"127.0.0.1", "localhost"}
MAX_UPLOAD_MB = 300
KEEP_RESULTS = 40


class Workspace:
    """The loaded datasets and the analyses already computed for them."""

    def __init__(self, settings: Settings = Settings()):
        self.settings = settings
        self.datasets: OrderedDict[str, tuple[pd.DataFrame, QualityReport, str]] = OrderedDict()
        self.results: OrderedDict[tuple, tuple[dict, pd.DataFrame]] = OrderedDict()
        self.lock = threading.Lock()

    def add(self, path: Path, name: str, key: str | None = None, **options) -> str:
        events, quality = load_events(path, settings=self.settings, **options)
        quality.source = name
        with self.lock:
            key = key or f"file{sum(k.startswith('file') for k in self.datasets) + 1}"
            self.datasets[key] = (events, quality, name)
        return key

    def describe(self) -> list[dict]:
        return [
            {
                "id": key,
                "name": name,
                "events": len(events),
                "first_day": events["timestamp"].min().strftime("%Y-%m-%d"),
                "last_day": events["timestamp"].max().strftime("%Y-%m-%d"),
                "categories": events["category_id"].value_counts().head(200).index.tolist(),
            }
            for key, (events, _, name) in self.datasets.items()
        ]

    def result(self, key: str, start: str | None, end: str | None, category: str | None) -> tuple[dict, pd.DataFrame]:
        if key not in self.datasets:
            raise DataError("找不到这份数据，请刷新页面。", "Unknown dataset. Please reload the page.")
        for value in (start, end):
            if value and pd.isna(pd.to_datetime(value, format="%Y-%m-%d", errors="coerce")):
                raise DataError("日期格式应为 2024-01-31。", "Dates must look like 2024-01-31.")
        query = (key, start or None, end or None, category or None)
        with self.lock:  # one analysis at a time; a repeated question is answered from memory
            if query not in self.results:
                events, quality, name = self.datasets[key]
                self.results[query] = analyze(subset(events, *query[1:]), quality, self.settings, name=name)
                if len(self.results) > KEEP_RESULTS:
                    self.results.popitem(last=False)
            self.results.move_to_end(query)
            return self.results[query]


def create_app(workspace: Workspace) -> Flask:
    app = Flask(__name__, static_folder=str(report.WEB), static_url_path="")
    app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_MB * 1024 * 1024
    app.json.ensure_ascii = False

    def selected() -> tuple[dict, pd.DataFrame]:
        names = ("dataset", "start", "end", "category")
        return workspace.result(*(request.args.get(name) for name in names))

    @app.before_request
    def refuse_other_sites():
        """A web page elsewhere must not be able to read or send data through the visitor's browser."""
        origin = request.headers.get("Origin")
        if urlsplit(f"//{request.host}").hostname not in LOCAL_HOSTS:
            abort(403)
        if origin and urlsplit(origin).hostname not in LOCAL_HOSTS:
            abort(403)

    @app.get("/")
    def index():
        return app.send_static_file("index.html")

    @app.get("/api/datasets")
    def datasets():
        return jsonify(workspace.describe())

    @app.get("/api/analysis")
    def analysis():
        return jsonify(selected()[0])

    @app.get("/api/users.csv")
    def users():
        text = "\ufeff" + report.users_csv(selected()[1])
        return Response(text, mimetype="text/csv", headers={"Content-Disposition": "attachment; filename=users.csv"})

    @app.post("/api/datasets")
    def upload():
        # The page sends the raw file; the name is used for display and to recognize .gz only.
        name = Path(request.args.get("name", "upload.csv").replace("\\", "/")).name or "upload.csv"
        suffix = "".join(Path(name).suffixes[-2:]).lower()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / f"upload{suffix if suffix in {'.csv.gz', '.gz', '.xlsx', '.xls'} else '.csv'}"
            with path.open("wb") as target:
                while chunk := request.stream.read(1 << 20):
                    target.write(chunk)
            key = workspace.add(path, name)
        return jsonify({"id": key, "datasets": workspace.describe()}), 201

    @app.errorhandler(DataError)
    def bad_data(error: DataError):
        return jsonify({"error": {"zh": error.zh, "en": error.en}}), 400

    @app.errorhandler(413)
    def too_large(_):
        return jsonify(
            {
                "error": {
                    "zh": f"文件超过 {MAX_UPLOAD_MB} MB。大文件请用命令行，并加上 --sample-users 抽样。",
                    "en": f"The file is larger than {MAX_UPLOAD_MB} MB. Use the command line with --sample-users instead.",
                }
            }
        ), 413

    return app
