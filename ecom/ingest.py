"""Read an event file, map it to one schema, clean it, and count what every step did.

Three input formats are recognized automatically:

* ``native``: a CSV with a header (user_id, item_id, category_id, behavior_type, timestamp, price)
* ``taobao``: UserBehavior.csv from Alibaba Tianchi (no header, Unix timestamps, pv/buy/cart/fav)
* ``rees46``: the REES46 multi-category store files from Kaggle (event_time, event_type, ...)
"""

from __future__ import annotations

import csv
import gzip
import warnings
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from .config import Settings

REQUIRED = ("user_id", "item_id", "behavior_type", "timestamp")
COLUMNS = ("user_id", "item_id", "category_id", "behavior_type", "timestamp", "price")
UNKNOWN_CATEGORY = "unknown"

# The order also breaks ties between events of one user in the same second.
BEHAVIOR_RANK = {"view": 0, "favorite": 1, "cart": 2, "purchase": 3}
BEHAVIOR_ALIASES = {
    "view": "view", "pv": "view", "click": "view", "clk": "view",
    "favorite": "favorite", "fav": "favorite", "favourite": "favorite", "collect": "favorite",
    "cart": "cart", "add_to_cart": "cart", "addtocart": "cart",
    "purchase": "purchase", "buy": "purchase", "pay": "purchase", "order": "purchase",
}  # fmt: skip
IGNORED_BEHAVIORS = {"remove_from_cart"}
COLUMN_ALIASES = {
    "user_id": ("user_id", "userid", "user", "uid", "customer_id"),
    "item_id": ("item_id", "itemid", "item", "product_id", "sku_id", "goods_id"),
    "category_id": ("category_id", "categoryid", "category", "cate_id", "item_category", "category_code"),
    "behavior_type": ("behavior_type", "behavior", "event_type", "action_type", "action", "event"),
    "timestamp": ("timestamp", "event_time", "time", "datetime", "ts"),
    "price": ("price",),
}
TEXT_TIME_FORMATS = ("%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M", "%Y.%m.%d %H:%M:%S")
DIGIT_TIME_FORMATS = {8: "%Y%m%d", 10: "%Y%m%d%H", 12: "%Y%m%d%H%M", 14: "%Y%m%d%H%M%S"}  # 20240131201500
CHUNK_ROWS = 1_000_000


class DataError(ValueError):
    """The file cannot be analyzed; the message says why and what to do, in two languages."""

    def __init__(self, zh: str, en: str):
        super().__init__(en)
        self.zh, self.en = zh, en


@dataclass
class QualityReport:
    source: str
    format: str
    timezone: str | None  # None when the times were used as written
    precision: str = "second"  # "hour" or "day" when the timestamps carry no more than that
    rows_read: int = 0
    rows_malformed: int = 0
    rows_sampled_out: int = 0
    rows_clean: int = 0
    steps: list[dict] = field(default_factory=list)
    has_price: bool = False

    def record(self, key: str, rows: int, action: str = "dropped", **detail) -> None:
        self.steps.append({"key": key, "rows": int(rows), "action": action, **detail})


def load_events(
    path: str | Path,
    *,
    fmt: str = "auto",
    sample_users: float = 1.0,
    start: str | None = None,
    end: str | None = None,
    timezone: str | None = None,
    keep_bots: bool = False,
    settings: Settings = Settings(),
) -> tuple[pd.DataFrame, QualityReport]:
    """Load, clean and sort an event file. ``start`` and ``end`` are dates, both included."""
    path = Path(path)
    if not path.is_file():
        raise DataError(f"找不到文件：{path}", f"File not found: {path}")
    if path.suffix.lower() in {".xlsx", ".xls"}:
        raise DataError(
            "暂不支持 Excel 文件，请先另存为 CSV。", "Excel files are not supported. Save the sheet as CSV first."
        )
    if not 0 < sample_users <= 1:
        raise DataError("用户抽样比例要大于 0、不超过 1。", "The share of users must be above 0 and at most 1.")

    header, delimiter, encoding = _peek(path)
    fmt = detect_format(header) if fmt == "auto" else fmt
    timezone = timezone or ("UTC" if fmt == "rees46" else "Asia/Shanghai")
    report = QualityReport(source=path.name, format=fmt, timezone=timezone)

    chunks = []
    for raw in _read(path, fmt, header, delimiter, encoding, report):
        report.rows_read += len(raw)
        if sample_users < 1:
            hashed = pd.util.hash_array(raw["user_id"].astype(str).to_numpy(dtype=object))
            keep = hashed % 10_000 < sample_users * 10_000
            report.rows_sampled_out += int((~keep).sum())
            raw = raw[keep]
        chunks.append(raw)
    events = pd.concat(chunks, ignore_index=True) if chunks else pd.DataFrame()
    if events.empty:
        raise DataError("文件里没有数据行。", "The file has no data rows.")
    events = _clean(events, report, start, end, keep_bots, settings)
    return events, report


def subset(
    events: pd.DataFrame, start: str | None = None, end: str | None = None, category: str | None = None
) -> pd.DataFrame:
    """Keep only some dates or one category. Day numbers restart at the first day that is left."""
    day = events["timestamp"].dt.normalize()
    keep = pd.Series(True, index=events.index)
    if start:
        keep &= day >= pd.Timestamp(start)
    if end:
        keep &= day <= pd.Timestamp(end)
    if category:
        keep &= events["category_id"] == category
    if not keep.any():
        raise DataError("没有符合筛选条件的数据。", "No events match these filters.")
    part = events[keep]
    first_day = part["timestamp"].min().normalize()
    return part.assign(day_idx=(part["timestamp"].dt.normalize() - first_day).dt.days)


def detect_format(first_row: list[str]) -> str:
    cells = [cell.strip().lower() for cell in first_row]
    if len(cells) == 5 and cells[3] in {"pv", "buy", "cart", "fav"} and cells[0].isdigit():
        return "taobao"
    if {"event_time", "event_type", "product_id", "user_id"} <= set(cells):
        return "rees46"
    return "native"


def _open(path: Path):
    return gzip.open(path, "rb") if path.suffix == ".gz" else path.open("rb")


def _peek(path: Path) -> tuple[list[str], str, str]:
    """First row, delimiter and encoding. Excel in China often saves CSV as GBK."""
    with _open(path) as handle:
        head = handle.read(200_000)
    if not head.strip():
        raise DataError("文件是空的。", "The file is empty.")
    encoding = "utf-8-sig"
    try:
        # The cut may split a character, so ignore an error in the last few bytes only.
        text = head.decode(encoding)
    except UnicodeDecodeError as error:
        if error.start < len(head) - 4:
            encoding = "gb18030"
        text = head.decode(encoding, errors="replace")
    line = text.lstrip("\r\n").splitlines()[0]
    delimiter = max(",\t;|", key=line.count)
    return next(csv.reader([line], delimiter=delimiter)), delimiter, encoding


def _read_csv(path: Path, report: QualityReport, **options) -> Iterator[pd.DataFrame]:
    """pandas in chunks, counting the lines it had to skip because they have too many fields.

    All columns are read on purpose: with ``usecols`` pandas would accept such lines silently.
    """
    reader = pd.read_csv(
        path, chunksize=CHUNK_ROWS, low_memory=False, on_bad_lines="warn", skipinitialspace=True, **options
    )
    while True:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            chunk = next(reader, None)
        report.rows_malformed += sum(str(w.message).count("Skipping line") for w in caught)
        if chunk is None:
            return
        yield chunk


def _read(
    path: Path, fmt: str, header: list[str], delimiter: str, encoding: str, report: QualityReport
) -> Iterator[pd.DataFrame]:
    """Yield chunks that have exactly COLUMNS, whatever the input format."""
    options = {"sep": delimiter, "encoding": encoding}
    if fmt == "taobao":
        names = ["user_id", "item_id", "category_id", "behavior_type", "timestamp"]
        for chunk in _read_csv(path, report, header=None, names=names, **options):
            yield chunk.reindex(columns=COLUMNS)
        return

    found = {name.strip().lower(): name for name in header}
    if fmt == "rees46":
        # category_code is readable but often empty; category_id is always there.
        mapping = {
            "user_id": "user_id",
            "item_id": "product_id",
            "behavior_type": "event_type",
            "timestamp": "event_time",
            "price": "price",
        }
        options["dtype"] = {found[c]: "string" for c in ("category_id", "user_session") if c in found}
        for chunk in _read_csv(path, report, **options):
            out = pd.DataFrame(
                {name: chunk[found[source]] if source in found else None for name, source in mapping.items()}
            )
            code = chunk[found["category_code"]] if "category_code" in found else None
            ids = chunk[found["category_id"]] if "category_id" in found else None
            out["category_id"] = ids if code is None else code.astype("string").fillna(ids)
            if "user_session" in found:
                out["source_session"] = chunk[found["user_session"]].str.strip().replace("", pd.NA)
            yield out
        return

    mapping = {}
    for name, aliases in COLUMN_ALIASES.items():
        match = next((found[a] for a in aliases if a in found), None)
        if match is not None:
            mapping[match] = name
    missing = [name for name in REQUIRED if name not in mapping.values()]
    if missing:
        absent, present = ", ".join(missing), ", ".join(header[:12])
        raise DataError(
            f"缺少必需的列：{absent}。文件里有：{present}。"
            "必需列是 user_id、item_id、behavior_type、timestamp；category_id 和 price 可选。",
            f"Missing columns: {absent}. The file has: {present}. "
            "Needed: user_id, item_id, behavior_type, timestamp (category_id and price are optional).",
        )
    # Ids as text: with a gap in the column pandas would use floats and round 18-digit ids.
    options["dtype"] = {source: "string" for source, name in mapping.items() if name.endswith("_id")}
    for chunk in _read_csv(path, report, **options):
        yield chunk.rename(columns=mapping).reindex(columns=COLUMNS)


def _clean(
    events: pd.DataFrame, report: QualityReport, start: str | None, end: str | None, keep_bots: bool, settings: Settings
) -> pd.DataFrame:
    def drop(keep: pd.Series, key: str, **detail) -> None:
        nonlocal events
        report.record(key, (~keep).sum(), **detail)
        events = events[keep]

    behavior = events["behavior_type"].astype("string").str.strip().str.lower()
    filled = events[["user_id", "item_id"]].notna().all(axis=1) & behavior.fillna("").ne("")
    filled &= events["timestamp"].notna()
    drop(filled, "missing_required")

    behavior = behavior[events.index]
    ignored = behavior.isin(IGNORED_BEHAVIORS)
    if ignored.any():
        drop(~ignored, "ignored_behavior", values=sorted(behavior[ignored].unique()))
        behavior = behavior[events.index]
    known = behavior.map(BEHAVIOR_ALIASES)
    unknown = behavior[known.isna()].value_counts().head(5)
    drop(known.notna(), "unknown_behavior", values=[str(v) for v in unknown.index])
    if events.empty:
        values = ", ".join(map(str, unknown.index))
        raise DataError(
            f"没有认识的行为类型。文件里的值：{values}。应为 view、cart、favorite、purchase（或 pv、cart、fav、buy）。",
            f"No known behavior found. Values in the file: {values}. "
            "Expected view, cart, favorite, purchase (or pv, cart, fav, buy).",
        )
    events = events.assign(behavior_type=known[events.index].astype(str))

    time, converted = _parse_time(events["timestamp"], report.timezone)
    if not converted:
        report.timezone = None
    if time.notna().mean() < 0.5:
        example = events["timestamp"].iloc[0]
        raise DataError(
            f"无法识别时间格式，例如“{example}”。请改成 2024-01-31 20:15:00 这样的格式。",
            f"Cannot read the timestamps, for example '{example}'. Use a format like 2024-01-31 20:15:00.",
        )
    drop(time.notna(), "bad_timestamp")
    events = events.assign(timestamp=time[events.index])

    if report.format == "taobao" and not (start or end):
        start, end = "2017-11-25", "2017-12-03"  # the period stated by the publisher
    if start or end:
        day = events["timestamp"].dt.normalize()
        inside = day.ge(pd.Timestamp(start or day.min())) & day.le(pd.Timestamp(end or day.max()))
        drop(inside, "outside_period", start=start, end=end)
        if events.empty:
            raise DataError("所选日期内没有数据。", "No events between the chosen dates.")
    drop(_main_period(events["timestamp"]), "stray_date")

    events = _fill_categories(events, report)
    drop(~events.duplicated(["user_id", "item_id", "behavior_type", "timestamp"]), "duplicate")

    if not keep_bots:
        intent = events["behavior_type"].ne("view").groupby(events["user_id"]).transform("any")
        daily = events.groupby(["user_id", events["timestamp"].dt.normalize()])["item_id"].transform("size")
        busiest = daily.groupby(events["user_id"]).transform("max")
        bot = ~intent & (busiest > settings.bot_daily_views)
        drop(~bot, "bot", users=int(events.loc[bot, "user_id"].nunique()))

    price = pd.to_numeric(events["price"], errors="coerce")
    price = price.where(price > 0)
    bought = events["behavior_type"].eq("purchase")
    report.has_price = bool(bought.any() and price[bought].notna().mean() >= 0.95)
    events = events.assign(price=price if report.has_price else np.nan)
    report.rows_clean = len(events)
    events = _finish(events)
    if (events["ts"] % 86400 == 0).all():
        report.precision = "day"
    elif (events["ts"] % 3600 == 0).all():
        report.precision = "hour"
    return events


def _parse_time(values: pd.Series, timezone: str) -> tuple[pd.Series, bool]:
    """Naive local time, and whether it was converted to ``timezone``.

    Numbers are Unix seconds, milliseconds, or dates such as 20240131; unreadable values become NaT.
    """
    numbers = pd.to_numeric(values, errors="coerce")
    if numbers.notna().mean() > 0.5:
        typical = numbers.median()
        if not (1e8 < typical < 2e9 or 1e11 < typical < 2e12):  # not between 1973 and 2033 in either unit
            text = numbers.round().astype("Int64").astype("string")
            pattern = DIGIT_TIME_FORMATS.get(len(str(int(typical))), "%Y%m%d%H%M%S")
            return pd.to_datetime(text, format=pattern, errors="coerce").dt.as_unit("s"), False
        seconds = numbers / 1000 if typical > 1e11 else numbers
        seconds = seconds.where(seconds.between(0, 4e9))
        time = pd.to_datetime(seconds, unit="s", utc=True)
        return time.dt.tz_convert(timezone).dt.tz_localize(None).dt.as_unit("s"), True

    text = values.astype("string").str.strip()
    text = text.where(text.str.match(r"\d", na=False))  # pandas would read "today" as a date
    zoned = text.str.contains(r"(?:UTC|Z|[+-]\d\d:?\d\d)$", regex=True, na=False)
    if zoned.mean() > 0.5:
        time = pd.to_datetime(text.str.replace(r"\s*UTC$", "", regex=True), format="ISO8601", errors="coerce", utc=True)
        return time.dt.tz_convert(timezone).dt.tz_localize(None).dt.as_unit("s"), True
    time = pd.to_datetime(text, format="ISO8601", errors="coerce")
    for pattern in TEXT_TIME_FORMATS:
        left = time.isna()
        if not left.any():
            break
        time = time.fillna(pd.to_datetime(text[left], format=pattern, errors="coerce"))
    return time.dt.as_unit("s"), False


def _main_period(time: pd.Series) -> pd.Series:
    """False for a handful of events far away from all others, such as 1970 or 2099.

    Days more than 30 days apart form separate blocks. Small blocks are dropped only if together
    they hold under 0.5% of the events; otherwise the gap is real and everything stays.
    """
    day = time.dt.normalize()
    counts = day.value_counts().sort_index()
    gap = counts.index.to_series().diff() > pd.Timedelta(days=30)
    block = gap.cumsum()
    sizes = counts.groupby(block).sum()
    keep = day.map(block).eq(sizes.idxmax())
    return keep if (~keep).mean() < 0.005 else pd.Series(True, index=time.index)


def _fill_categories(events: pd.DataFrame, report: QualityReport) -> pd.DataFrame:
    """Take a missing category from other rows of the same item when they all agree."""
    category = events["category_id"].astype("string").str.strip()
    category = category.str.replace(r"^(\d+)\.0$", r"\1", regex=True)  # 12.0 from a column with gaps
    category = category.mask(category.eq(""))
    missing = category.isna()
    if missing.any():
        pairs = pd.DataFrame({"item": events["item_id"], "category": category}).dropna().drop_duplicates()
        single = pairs.drop_duplicates("item", keep=False).set_index("item")["category"]
        category = category.fillna(events["item_id"].map(single).astype("string"))
    still = category.isna()
    report.record("category_filled", (missing & ~still).sum(), action="repaired")
    report.record("category_unknown", still.sum(), action="labeled")
    return events.assign(category_id=category.fillna(UNKNOWN_CATEGORY).astype(str))


def _finish(events: pd.DataFrame) -> pd.DataFrame:
    """Sort each user's events in time and add the columns the SQL needs."""
    for column in ("user_id", "item_id"):
        events[column] = _tidy_ids(events[column])
    events = events.assign(rank=events["behavior_type"].map(BEHAVIOR_RANK))
    events = events.sort_values(["user_id", "timestamp", "rank"], kind="stable", ignore_index=True)
    time = events["timestamp"]
    first_day = time.min().normalize()
    return pd.DataFrame(
        {
            **({"source_session": events["source_session"]} if "source_session" in events else {}),
            "event_id": np.arange(1, len(events) + 1),
            "user_id": events["user_id"],
            "item_id": events["item_id"],
            "category_id": events["category_id"],
            "behavior_type": events["behavior_type"],
            "timestamp": time,
            "ts": (time - pd.Timestamp(0)) // pd.Timedelta(seconds=1),
            "day_idx": (time.dt.normalize() - first_day).dt.days,
            "weekday": time.dt.day_of_week,
            "hour": time.dt.hour,
            "price": events["price"].astype(float),
        }
    )


def _tidy_ids(ids: pd.Series) -> pd.Series:
    """Whole numbers become integers; if any id is something else, all stay text. Either way they sort and join."""
    if pd.api.types.is_integer_dtype(ids):
        return ids.astype("int64")
    text = ids.astype(str).str.strip().str.replace(r"^(\d+)\.0$", r"\1", regex=True)
    numeric = text.str.fullmatch(r"0|[1-9]\d{0,17}").all()
    return text.astype("int64") if numeric else text.astype(object)
