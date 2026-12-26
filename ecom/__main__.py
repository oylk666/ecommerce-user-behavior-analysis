"""Command line: python -m ecom run | serve | simulate"""

from __future__ import annotations

import argparse
import dataclasses
import locale
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

from .config import DEMO_CSV, DEMO_TRUTH, RANDOM_CSV, ROOT, Settings
from .ingest import DataError, load_events

MESSAGES = {
    "zh": {
        "reading": "读取 {name}",
        "kept": "  {read:,} 行，清洗后 {clean:,} 行，{users:,} 个用户，{first} 至 {last}",
        "warning": "注意",
        "finding": "发现",
        "none": "未发现",
        "saved": "已保存",
        "serving": "看板地址：{url}  （按 Ctrl+C 停止）",
        "missing": "缺少依赖：{name}。请先运行 pip install -r requirements.txt",
        "simulated": "已生成 {rows:,} 行：{path}",
        "done": "用时 {seconds:.1f} 秒",
    },
    "en": {
        "reading": "Reading {name}",
        "kept": "  {read:,} rows, {clean:,} after cleaning, {users:,} users, {first} to {last}",
        "warning": "Warning",
        "finding": "Finding",
        "none": "No evidence",
        "saved": "Saved",
        "serving": "Dashboard: {url}  (Ctrl+C to stop)",
        "missing": "Missing package: {name}. Run pip install -r requirements.txt first",
        "simulated": "Wrote {rows:,} rows to {path}",
        "done": "Took {seconds:.1f} s",
    },
}


def default_language() -> str:
    code = (locale.getlocale()[0] or "").lower()
    return "zh" if code.startswith(("zh", "chinese")) else "en"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m ecom", description="E-commerce user behavior analysis")
    commands = parser.add_subparsers(dest="command", required=True)

    data = argparse.ArgumentParser(add_help=False)
    data.add_argument("file", nargs="?", type=Path, help="CSV or CSV.gz; without it the demo data is used")
    data.add_argument("--format", default="auto", choices=["auto", "native", "taobao", "rees46"])
    data.add_argument(
        "--sample-users", type=float, default=1.0, metavar="SHARE", help="keep this share of users, e.g. 0.02"
    )
    data.add_argument("--start", metavar="DATE", help="first day to include, e.g. 2024-01-01")
    data.add_argument("--end", metavar="DATE", help="last day to include")
    data.add_argument("--timezone", help="time zone for Unix or UTC timestamps, e.g. Asia/Shanghai")
    data.add_argument(
        "--keep-bots", action="store_true", help="do not remove accounts that only view, hundreds of times a day"
    )

    language = argparse.ArgumentParser(add_help=False)
    language.add_argument("--lang", choices=["zh", "en"], default=default_language())

    run = commands.add_parser(
        "run", parents=[data, language], help="analyze and save dashboard.html, analysis.json, users.csv"
    )
    run.add_argument("--output", type=Path, default=ROOT / "output", metavar="FOLDER")
    run.add_argument(
        "--database", type=Path, metavar="FILE", help="also save the SQLite database, to query it yourself"
    )
    run.add_argument("--open", action="store_true", help="open the dashboard when done")

    serve = commands.add_parser(
        "serve", parents=[data, language], help="start the interactive dashboard on this computer"
    )
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--no-browser", action="store_true")

    simulate = commands.add_parser("simulate", parents=[language], help="generate demo data with known patterns")
    simulate.add_argument("--users", type=int)
    simulate.add_argument("--days", type=int)
    simulate.add_argument("--seed", type=int)
    simulate.add_argument("--output", type=Path, default=DEMO_CSV, metavar="FILE")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    text = MESSAGES[args.lang]
    try:
        return {"run": run, "serve": serve, "simulate": simulate}[args.command](args, text)
    except DataError as error:
        print(getattr(error, args.lang), file=sys.stderr)
        return 2
    except ModuleNotFoundError as error:
        print(text["missing"].format(name=error.name), file=sys.stderr)
        return 1


def _options(args: argparse.Namespace) -> dict:
    return {
        "fmt": args.format,
        "sample_users": args.sample_users,
        "start": args.start,
        "end": args.end,
        "timezone": args.timezone,
        "keep_bots": args.keep_bots,
    }


def run(args: argparse.Namespace, text: dict) -> int:
    from . import report
    from .pipeline import analyze

    began = time.perf_counter()
    # Without a file: the demo, and next to it the random sample, where nothing should be found.
    sources = [("data", args.file)] if args.file else [("demo", DEMO_CSV), ("random", RANDOM_CSV)]
    datasets, first_users = [], None
    for key, path in sources:
        print(text["reading"].format(name=path.name))
        events, quality = load_events(path, **_options(args))
        database = args.database if args.database and not datasets else ":memory:"
        result, users = analyze(events, quality, Settings(), database)
        first_users = users if first_users is None else first_users
        datasets.append({"id": key, "result": result})
        meta = result["meta"]
        print(
            text["kept"].format(
                read=quality.rows_read,
                clean=quality.rows_clean,
                users=len(users),
                first=meta["first_day"],
                last=meta["last_day"],
            )
        )
        for insight in result["insights"]:
            print(f"  [{text[insight['kind']]}] {insight['title'][args.lang]}")
    for path in report.write(args.output, datasets, first_users):
        print(f"{text['saved']} {path}")
    print(text["done"].format(seconds=time.perf_counter() - began))
    if args.open:
        webbrowser.open((args.output / "dashboard.html").resolve().as_uri())
    return 0


def serve(args: argparse.Namespace, text: dict) -> int:
    import logging

    from werkzeug.serving import make_server

    from .server import Workspace, create_app

    workspace = Workspace()
    if args.file:
        print(text["reading"].format(name=args.file.name))
        workspace.add(args.file, args.file.name, **_options(args))
    else:
        workspace.add(DEMO_CSV, DEMO_CSV.name, "demo")
        workspace.add(RANDOM_CSV, RANDOM_CSV.name, "random")
    port = next(p for p in (args.port, *range(args.port + 1, args.port + 20), 0) if _is_free(p))
    server = make_server("127.0.0.1", port, create_app(workspace), threaded=True)
    url = f"http://127.0.0.1:{server.server_port}"
    logging.getLogger("werkzeug").setLevel(logging.ERROR)  # no line per request
    print(text["serving"].format(url=url), flush=True)
    if not args.no_browser:
        threading.Timer(0.5, webbrowser.open, [url]).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()
    return 0


def _is_free(port: int) -> bool:
    with socket.socket() as probe:
        return port == 0 or probe.connect_ex(("127.0.0.1", port)) != 0


def simulate(args: argparse.Namespace, text: dict) -> int:
    from .simulate import SimConfig, write_demo

    chosen = {name: getattr(args, name) for name in ("users", "days", "seed") if getattr(args, name) is not None}
    truth = (
        DEMO_TRUTH if args.output == DEMO_CSV else args.output.with_name(args.output.name.split(".")[0] + "_truth.json")
    )
    events = write_demo(args.output, truth, dataclasses.replace(SimConfig(), **chosen))
    print(text["simulated"].format(rows=len(events), path=args.output))
    return 0


if __name__ == "__main__":
    sys.exit(main())
