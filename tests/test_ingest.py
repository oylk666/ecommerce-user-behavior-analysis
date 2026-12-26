"""Reading files: formats, time zones, cleaning steps and helpful errors."""

import numpy as np
import pandas as pd
import pytest

from ecom.ingest import DataError, load_events, subset

VIEW = (1, 10, "x", "view", "2024-01-05 10:00:00")


def steps(report):
    return {step["key"]: step["rows"] for step in report.steps if step["rows"]}


def test_every_planted_problem_is_found(demo, truth):
    events, report = demo
    dirt = truth["dirty"]
    found = steps(report)
    assert len(events) == report.rows_clean == truth["clean_events"]
    assert found["category_filled"] == dirt["missing_category"]
    assert found["duplicate"] == dirt["duplicates"]
    assert found["unknown_behavior"] == dirt["invalid_behavior"]
    # "N/A" and "null" are read as missing, the impossible date as unreadable
    assert found["missing_required"] + found["bad_timestamp"] == dirt["bad_timestamp"]
    assert found["stray_date"] == dirt["absurd_date"]
    assert found["bot"] == dirt["bot_events"]
    dropped = sum(step["rows"] for step in report.steps if step["action"] == "dropped")
    assert report.rows_read - dropped == report.rows_clean


def test_original_sample_loses_no_rows():
    # Version 1 dropped 20 rows without a category; all of them can be filled from the same item.
    from ecom.config import RANDOM_CSV

    events, report = load_events(RANDOM_CSV)
    assert len(events) == 8000
    assert steps(report) == {"category_filled": 20}


def test_taobao_format_uses_beijing_time(tmp_path):
    path = tmp_path / "UserBehavior.csv"
    # 1511544070 is the first row of the real file: 2017-11-25 01:21:10 in Beijing.
    path.write_text(
        "1,2268318,2520377,pv,1511544070\n1,2268318,2520377,cart,1511561733\n"
        "1,2268318,2520377,fav,1511561734\n1,2268318,2520377,buy,1511572885\n"
        "2,5,6,pv,1511539199\n"
    )  # one second before the published period
    events, report = load_events(path)
    assert report.format == "taobao"
    assert events["timestamp"].iloc[0] == pd.Timestamp("2017-11-25 01:21:10")
    assert events["behavior_type"].tolist() == ["view", "cart", "favorite", "purchase"]
    assert steps(report) == {"outside_period": 1}


def test_rees46_format(tmp_path):
    path = tmp_path / "2019-Oct.csv"
    path.write_text(
        "event_time,event_type,product_id,category_id,category_code,brand,price,user_id,user_session\n"
        "2019-10-01 00:00:00 UTC,view,44600062,2103807459595387724,,shiseido,35.79,541312140,a\n"
        "2019-10-01 00:01:00 UTC,cart,3900821,2053013552326770905,appliances.water_heater,aqua,33.20,554748717,b\n"
        "2019-10-01 00:01:30 UTC,remove_from_cart,3900821,2053013552326770905,appliances.water_heater,aqua,33.20,554748717,b\n"
        "2019-10-01 00:02:00 UTC,purchase,3900821,2053013552326770905,appliances.water_heater,aqua,33.20,554748717,b\n"
    )
    events, report = load_events(path)
    assert report.format == "rees46"
    assert events["category_id"].tolist() == [
        "2103807459595387724",
        "appliances.water_heater",
        "appliances.water_heater",
    ]
    assert steps(report) == {"ignored_behavior": 1}
    assert report.has_price
    shifted, _ = load_events(path, timezone="Asia/Shanghai")
    assert shifted["timestamp"].iloc[0] == pd.Timestamp("2019-10-01 08:00:00")


def test_excel_export_in_gbk_with_other_headers(write_csv):
    rows = [
        (1, 10, "女装", "浏览?", "2024/1/5 8:05"),
        (1, 10, "女装", "PV", "2024/1/5 8:05"),
        (1, 10, "女装", "Buy", "2024/1/6 18:30"),
    ]
    path = write_csv(rows, columns=("userid", "goods_id", "category", "action", "time"), encoding="gbk")
    events, _ = load_events(path)
    assert events["category_id"].unique().tolist() == ["女装"]
    assert events["behavior_type"].tolist() == ["view", "purchase"]
    assert events["timestamp"].iloc[1] == pd.Timestamp("2024-01-06 18:30")


def test_events_in_the_same_second_keep_their_logical_order(write_csv):
    time = "2024-01-05 10:00:00"
    events, _ = load_events(write_csv([(1, 10, "x", b, time) for b in ("purchase", "cart", "view")]))
    assert events["behavior_type"].tolist() == ["view", "cart", "purchase"]


def test_long_ids_survive_a_gap_in_the_column(tmp_path):
    # As floats, both ids would round to 612345678901234560.
    path = tmp_path / "events.csv"
    path.write_text(
        "user_id,item_id,category_id,behavior_type,timestamp\n"
        "612345678901234567,1,2053013555631882655,view,2024-01-05 10:00:00\n"
        "612345678901234568,1,,view,2024-01-05 10:00:00\n"
        ",1,2053013555631882655,view,2024-01-05 10:00:00\n"
    )
    events, _ = load_events(path)
    assert events["user_id"].tolist() == [612345678901234567, 612345678901234568]
    assert events["category_id"].unique().tolist() == ["2053013555631882655"]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("20240131", "2024-01-31"),
        ("20240131201500", "2024-01-31 20:15"),
        ("1706703300", "2024-01-31 20:15"),  # Unix seconds, shown in Beijing time
        ("1706703300000", "2024-01-31 20:15"),
    ],
)
def test_numbers_as_dates_or_unix_time(write_csv, value, expected):
    events, _ = load_events(write_csv([(1, 10, "x", "view", value)]))
    assert events["timestamp"].iloc[0] == pd.Timestamp(expected)


def test_text_ids_and_mixed_ids(write_csv):
    events, _ = load_events(write_csv([VIEW, ("u-7", "sku-1", "x", "view", "2024-01-05 11:00:00")]))
    assert set(events["user_id"]) == {"1", "u-7"}


def test_real_gaps_are_kept_but_stray_dates_go(write_csv):
    days = [f"2024-01-{d:02d} 09:00:00" for d in range(1, 29)]
    half = [(u, 1, "x", "view", day) for u in range(20) for day in days]
    summer = [(u, i, c, b, t.replace("2024-01", "2024-07")) for u, i, c, b, t in half]
    events, _ = load_events(write_csv(half + summer))  # two seasons: a real gap
    assert len(events) == len(half) * 2
    events, report = load_events(write_csv([*half, (1, 1, "x", "view", "1970-01-01 08:00:00")]))
    assert steps(report) == {"stray_date": 1}


def test_bots_only_view_and_can_be_kept(write_csv):
    start = pd.Timestamp("2024-01-05")
    times = [(start + pd.Timedelta(seconds=20 * k)).strftime("%Y-%m-%d %H:%M:%S") for k in range(400)]
    bot = [(9, k, "x", "view", t) for k, t in enumerate(times)]
    shopper = [(8, k, "x", "view", t) for k, t in enumerate(times)] + [(8, 1, "x", "cart", times[-1])]
    path = write_csv(bot + shopper)
    events, report = load_events(path)
    assert set(events["user_id"]) == {8}  # equally active, but shows interest
    assert steps(report) == {"bot": 400}
    assert load_events(path, keep_bots=True)[0]["user_id"].nunique() == 2


def test_sampling_keeps_whole_users(demo):
    from ecom.config import DEMO_CSV

    events, report = load_events(DEMO_CSV, sample_users=0.2)
    full = demo[0].groupby("user_id").size()
    part = events.groupby("user_id").size()
    assert 0.15 < len(part) / len(full) < 0.25
    assert (part == full[part.index]).all()
    assert report.rows_sampled_out > 0


def test_timestamp_precision_is_reported(write_csv):
    assert load_events(write_csv([VIEW, (1, 11, "x", "view", "2024-01-05 11:00:00")]))[1].precision == "hour"
    assert load_events(write_csv([(1, 10, "x", "view", "2024-01-05")]))[1].precision == "day"


def test_malformed_lines_are_counted(tmp_path):
    path = tmp_path / "events.csv"
    path.write_text(
        "user_id,item_id,behavior_type,timestamp\n1,2,view,2024-01-01 10:00:00\n1,2,view,2024-01-01 11:00:00,x,y\n"
    )
    assert load_events(path)[1].rows_malformed == 1


def test_subset_restarts_the_day_count(demo):
    part = subset(demo[0], start="2024-02-01", end="2024-02-10", category="女装")
    assert part["day_idx"].min() == 0
    assert part["timestamp"].max() < pd.Timestamp("2024-02-11")
    assert part["category_id"].unique().tolist() == ["女装"]
    assert np.all(np.diff(part["event_id"]) > 0)


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("", "empty"),
        ("user_id,item_id,behavior_type,timestamp\n", "no data rows"),
        ("user_id,what\n1,2\n", "Missing columns: item_id, behavior_type, timestamp"),
        ("user_id,item_id,behavior_type,timestamp\n1,2,jump,2024-01-01 10:00:00\n", "No known behavior"),
        ("user_id,item_id,behavior_type,timestamp\n1,2,view,today\n", "Cannot read the timestamps"),
    ],
)
def test_errors_say_what_is_wrong(tmp_path, content, message):
    path = tmp_path / "bad.csv"
    path.write_text(content)
    with pytest.raises(DataError, match=message) as caught:
        load_events(path)
    assert caught.value.zh  # every message also exists in Chinese


def test_missing_and_excel_files(tmp_path):
    with pytest.raises(DataError, match="not found"):
        load_events(tmp_path / "nowhere.csv")
    (tmp_path / "book.xlsx").write_bytes(b"PK")
    with pytest.raises(DataError, match="CSV"):
        load_events(tmp_path / "book.xlsx")
