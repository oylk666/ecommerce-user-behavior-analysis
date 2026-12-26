"""The exported page and the local server."""

import io
import json
import re

import pandas as pd
import pytest

from ecom import report
from ecom.__main__ import main
from ecom.config import RANDOM_CSV
from ecom.server import Workspace, create_app


@pytest.fixture(scope="module")
def client():
    workspace = Workspace()
    workspace.add(RANDOM_CSV, "sample_data.csv", "random")
    return create_app(workspace).test_client()


def test_page_is_self_contained(demo_result):
    html = report.page([{"id": "demo", "result": demo_result[0]}])
    assert report.LIVE_PAYLOAD not in html
    markup = re.sub(r"(<script[^>]*>).*?</script>", r"\1</script>", html, flags=re.S)  # tags only, not the code
    assert not re.search(r'<(script|link|img)[^>]+(src|href)="(?!data:)', markup)
    assert not re.search(r"url\((?!data:)", re.search(r"<style>(.*?)</style>", html, re.S)[1])
    data = json.loads(re.search(r'id="payload">(.*?)</script>', html, re.S)[1])
    assert data["datasets"][0]["result"]["overview"] == demo_result[0]["overview"]


def test_names_from_a_file_cannot_break_the_page(demo_result):
    evil = "</script><script>alert(1)</script>"
    html = report.page([{"id": "x", "result": {"meta": {"name": evil}}}])
    assert evil not in html
    assert html.count("</script>") == report.page([]).count("</script>")


def test_users_csv(demo_result):
    table = pd.read_csv(io.StringIO(report.users_csv(demo_result[1])))
    assert len(table) == demo_result[0]["overview"]["users"]
    assert table["purchase_score"].dropna().is_monotonic_decreasing
    assert table["orders"].sum() == demo_result[0]["overview"]["orders"]


def test_api_filters_and_reports_errors(client):
    listed = client.get("/api/datasets").get_json()
    assert [d["id"] for d in listed] == ["random"]
    full = client.get("/api/analysis?dataset=random").get_json()
    part = client.get("/api/analysis?dataset=random&start=2024-02-01&end=2024-02-29").get_json()
    assert (full["meta"]["days"], part["meta"]["days"]) == (90, 29)
    assert part["overview"]["orders"] < full["overview"]["orders"]
    for query in ("dataset=nope", "dataset=random&start=01.02.2024", "dataset=random&start=2031-01-01"):
        answer = client.get(f"/api/analysis?{query}")
        assert answer.status_code == 400
        assert set(answer.get_json()["error"]) == {"zh", "en"}


def test_upload_then_analyze(client):
    text = RANDOM_CSV.read_bytes()
    answer = client.post("/api/datasets?name=../../evil name.csv", data=text)
    assert answer.status_code == 201
    added = answer.get_json()
    assert added["datasets"][-1]["name"] == "evil name.csv"
    assert client.get(f"/api/analysis?dataset={added['id']}").get_json()["overview"]["users"] == 500
    export = client.get(f"/api/users.csv?dataset={added['id']}")
    assert export.data.startswith(b"\xef\xbb\xbfuser_id,")
    assert client.post("/api/datasets?name=x.csv", data=b"a,b\n1,2\n").status_code == 400


def test_other_websites_are_refused(client):
    assert client.get("/api/datasets", headers={"Host": "evil.example"}).status_code == 403
    assert client.post("/api/datasets", data=b"x", headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.get("/api/datasets", headers={"Origin": "http://127.0.0.1:8000"}).status_code == 200


def test_database_option_never_deletes_other_files(tmp_path, capsys):
    notes = tmp_path / "notes.txt"
    notes.write_text("important")
    options = ["run", str(RANDOM_CSV), "--output", str(tmp_path / "out"), "--lang", "en"]
    assert main([*options, "--database", str(notes)]) == 2
    assert notes.read_text() == "important"
    assert "already exists" in capsys.readouterr().err


def test_existing_sqlite_database_is_preserved(tmp_path):
    import sqlite3

    path = tmp_path / "existing.db"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE unrelated (id INTEGER)")
    db.close()
    original = path.read_bytes()
    assert main(["run", str(RANDOM_CSV), "--database", str(path), "--output", str(tmp_path)]) == 2
    assert path.read_bytes() == original


def test_command_line(tmp_path, capsys):
    assert (
        main(["run", str(RANDOM_CSV), "--output", str(tmp_path), "--database", str(tmp_path / "e.db"), "--lang", "zh"])
        == 0
    )
    assert {p.name for p in tmp_path.iterdir()} == {"dashboard.html", "analysis.json", "users.csv", "e.db"}
    assert "99% 的购买找不到先前的浏览" in capsys.readouterr().out
    assert main(["run", str(tmp_path / "nowhere.csv"), "--lang", "en"]) == 2
    assert "File not found" in capsys.readouterr().err


def test_source_sessions_and_revenue_precision(tmp_path):
    from ecom.ingest import load_events
    from ecom.pipeline import analyze

    path = tmp_path / "source.csv"
    path.write_text(
        "event_time,event_type,product_id,category_id,price,user_id,user_session\n"
        "2021-01-01 00:00:00 UTC,view,1,2,1,1,01\n"
        "2021-01-01 00:01:00 UTC,purchase,1,2,5125110.12,1,01\n"
        "2021-01-01 00:02:00 UTC,purchase,2,2,1.10,1,1\n"
        "2021-01-01 00:03:00 UTC,purchase,3,2,1.20,1,\n"
        "2021-01-01 00:04:00 UTC,purchase,4,2,1.50,2,01\n"
    )
    result, users = analyze(*load_events(path))
    report.write(tmp_path, [{"id": "source", "result": result}], users)
    data = json.loads((tmp_path / "analysis.json").read_text())
    overview = data["overview"]
    assert overview["orders"] == 2
    assert overview["source_purchase_sessions"] == 3
    assert overview["missing_purchase_sessions"] == 1
    assert overview["revenue"] == 5125113.92
    assert data["trends"]["daily"]["revenue"] == [5125113.92]
