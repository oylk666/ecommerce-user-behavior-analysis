"""Findings in words, in Chinese and English.

A pattern is reported only if it passes a significance test *and* is large enough to matter
(see ``Settings.alpha`` and ``Settings.min_effect``). Patterns that were tested and not found are
listed too, because "no evidence" is also a result. Problems with the data come first.
"""

from __future__ import annotations

from datetime import date

from .config import Settings
from .ingest import QualityReport

SEGMENT_NAMES = {
    "champions": ("重要价值客户", "Champions"),
    "keep_high": ("重要保持客户", "High value, slipping away"),
    "grow_high": ("重要发展客户", "High value, new"),
    "win_back_high": ("重要挽留客户", "High value, lost"),
    "loyal_low": ("一般价值客户", "Loyal, small baskets"),
    "keep_low": ("一般保持客户", "Small baskets, slipping away"),
    "grow_low": ("一般发展客户", "Small baskets, new"),
    "win_back_low": ("一般挽留客户", "Small baskets, lost"),
    "active_regular": ("活跃回头客", "Active regulars"),
    "sleeping_regular": ("沉睡回头客", "Sleeping regulars"),
    "recent_once": ("新近单次客户", "Recent one-time buyers"),
    "lost_once": ("流失单次客户", "Lost one-time buyers"),
    "interested": ("有意向未购买", "Interested, never bought"),
    "browsing": ("只浏览", "Only browsing"),
}


def percent(value: float) -> str:
    value *= 100
    return f"{value:.0f}%" if abs(value) >= 10 else f"{value:.1f}%" if abs(value) >= 0.1 else f"{value:.2f}%"


def p_text(p: float) -> str:
    return "p < 0.001" if p < 0.001 else f"p = {p:.3f}" if p < 0.1 else f"p = {p:.2f}"


def day_range(start: str, end: str) -> tuple[str, str]:
    a, b = date.fromisoformat(start), date.fromisoformat(end)
    zh, en = f"{a.month} 月 {a.day} 日", f"{a:%b} {a.day}"
    if a == b:
        return zh, en
    if a.month == b.month:
        return f"{a.month} 月 {a.day}–{b.day} 日", f"{en}–{b.day}"
    return f"{zh}–{b.month} 月 {b.day} 日", f"{en} – {b:%b} {b.day}"


def build(result: dict, quality: QualityReport, settings: Settings) -> list[dict]:
    """All findings, most important first."""
    found: list[dict] = []

    def add(
        kind: str,
        topic: str,
        title: tuple[str, str],
        detail: tuple[str, str],
        action: tuple[str, str] | None = None,
        rank: int = 5,
    ) -> None:
        """``rank`` orders findings by how directly someone can act on them; 1 comes first."""
        found.append(
            {
                "kind": kind,
                "topic": topic,
                "rank": rank,
                "title": _pair(title),
                "detail": _pair(detail),
                "action": _pair(action),
            }
        )

    _data_warnings(add, result, quality, settings)
    traceable = (result["funnel"]["untraceable_share"] or 0) < 0.2
    if traceable:
        _funnel(add, result["funnel"], settings)
        _categories(add, result["categories"], settings)
    _time(add, result, settings)
    _customers(add, result, settings)
    _model(add, result["model"])
    return sorted(found, key=lambda item: (("warning", "finding", "none").index(item["kind"]), item["rank"]))


def _pair(text: tuple[str, str] | None) -> dict | None:
    return {"zh": text[0], "en": text[1]} if text else None


def _data_warnings(add, result: dict, quality: QualityReport, settings: Settings) -> None:
    funnel, hours = result["funnel"], result["trends"]["hours"]
    untraceable = funnel["untraceable_share"] or 0
    if untraceable >= 0.2 and funnel["paths_total"] >= 20:
        count, total, days = funnel["paths"].get("nothing", 0), funnel["paths_total"], funnel["window_days"]
        add(
            "warning",
            "data",
            (
                f"{percent(untraceable)} 的购买找不到先前的浏览",
                f"{percent(untraceable)} of purchases have nothing before them",
            ),
            (
                f"{total:,} 次购买里有 {count:,} 次，之前 {days} 天内没看过、没加购也没收藏过同一件商品。"
                "真实用户一般先看再买，所以这份数据要么缺埋点，要么不是真实行为。漏斗和类目转化不能用来下结论。",
                f"In {count:,} of {total:,} purchases the user had not viewed, carted or saved that item in the {days} days "
                "before. Real users look before they buy, so tracking is incomplete or the data is not real behavior. "
                "Do not draw conclusions from the funnel or from category conversion.",
            ),
            ("先检查埋点或数据来源，再看下面的数字。", "Check tracking or the source of the data first."),
        )
    if quality.precision != "second":
        unit = {"day": ("天", "day"), "hour": ("小时", "hour")}[quality.precision]
        add(
            "warning",
            "data",
            (f"时间只精确到{unit[0]}", f"Timestamps are only accurate to the {unit[1]}"),
            (
                "同一段时间内的先后顺序无法判断，会话、漏斗和成交用时都不可靠。",
                "Events inside that unit cannot be ordered, so sessions, the funnel and time to purchase are unreliable.",
            ),
        )
    if hours["traffic_p"] < settings.alpha and not hours["quiet_start"] <= 6:
        start = hours["quiet_start"]
        span = f"{start}:00–{(start + 3) % 24}:00"
        add(
            "warning",
            "data",
            (f"访问最少的时段是 {span}，时区可能不对", f"The quietest hours are {span}: is the time zone right?"),
            (
                "通常凌晨最安静。如果时间戳是 UTC，小时规律会整体偏移。",
                "Shops are normally quietest before dawn. UTC timestamps would shift every hourly pattern.",
            ),
            ("用 --timezone 指定正确的时区后重跑。", "Rerun with the right --timezone."),
        )


def _funnel(add, funnel: dict, settings: Settings) -> None:
    after, without = funnel["rate_after_intent"], funnel["rate_without_intent"]
    days = funnel["window_days"]
    bought = funnel["bought_after_intent"] + funnel["bought_directly"]
    if after and funnel["intent"] >= 50 and bought >= 30 and after > 2 * (without or 0):
        share = funnel["bought_after_intent"] / bought
        add(
            "finding",
            "funnel",
            (
                f"加购或收藏过的商品，{percent(after)} 在 {days} 天内成交；其余只有 {percent(without)}",
                f"{percent(after)} of items put in cart or favorites are bought within {days} days, against {percent(without)} of the rest",
            ),
            (
                f"每 100 次商品浏览有 {funnel['intent_rate'] * 100:.1f} 次加购或收藏，{funnel['conversion']['value'] * 100:.1f} 次成交。"
                f"{percent(share)} 的成交都先经过加购或收藏。",
                f"Of 100 item views, {funnel['intent_rate'] * 100:.1f} lead to cart or favorites and {funnel['conversion']['value'] * 100:.1f} "
                f"to a purchase. {percent(share)} of purchases pass through cart or favorites first.",
            ),
            ("召回时优先联系加购、收藏后还没付款的用户。", "Contact users with unpaid cart or favorite items first."),
            rank=2,
        )
    times, total = funnel["time_to_purchase"], sum(funnel["time_to_purchase"])
    if total >= 50 and days >= 3:
        fast, slow = (times[0] + times[1]) / total, (times[3] + times[4]) / total
        add(
            "finding",
            "funnel",
            (
                f"{percent(fast)} 的成交发生在首次浏览后 1 小时内",
                f"{percent(fast)} of purchases happen within an hour of the first view",
            ),
            (f"另有 {percent(slow)} 隔了一天以上才买。", f"Another {percent(slow)} take longer than a day."),
            (
                "提醒放在浏览后第 1–3 天，针对还在犹豫的人。",
                "Send reminders one to three days after the view, for those still deciding.",
            ),
        )


def _categories(add, categories: dict, settings: Settings) -> None:
    overall = categories["overall"]
    rows = [r for r in categories["rows"] if r["conversion"]]
    if not overall or not rows:
        return
    base = overall["value"]
    weak = [r for r in rows if r["verdict"] == "weak"]
    strong = [r for r in rows if r["verdict"] == "strong"]
    if weak:
        row = max(weak, key=lambda r: r["journeys"] * (base - r["conversion"]["value"]))
        rate, lost = row["conversion"]["value"], row["journeys"] * (base - row["conversion"]["value"])
        first = row["journeys"] == max(r["journeys"] for r in rows)
        traffic = (
            ("浏览量最大", "gets the most views")
            if first
            else (f"占 {percent(row['traffic_share'])} 的浏览", f"gets {percent(row['traffic_share'])} of views")
        )
        add(
            "finding",
            "category",
            (
                f"“{row['name']}”{traffic[0]}，转化率只有整体的 {percent(rate / base)}",
                f"“{row['name']}” {traffic[1]} but converts at {percent(rate / base)} of the average",
            ),
            (
                f"每 100 次浏览成交 {rate * 100:.1f} 次，整体是 {base * 100:.1f} 次（{p_text(row['p'])}）。如果追平整体，这段时间大约能多 {lost:,.0f} 单。",
                f"{rate * 100:.1f} purchases per 100 views against {base * 100:.1f} overall ({p_text(row['p'])}). "
                f"Matching the average would have meant about {lost:,.0f} more purchases.",
            ),
            ("先查这个类目的价格、详情页和库存。", "Look at price, product pages and stock in this category."),
            rank=1,
        )
    if strong:
        row = max(strong, key=lambda r: r["conversion"]["value"])
        rate = row["conversion"]["value"]
        add(
            "finding",
            "category",
            (
                f"“{row['name']}”转化率是整体的 {rate / base:.1f} 倍，只占 {percent(row['traffic_share'])} 的浏览",
                f"“{row['name']}” converts {rate / base:.1f} times as well as average on {percent(row['traffic_share'])} of views",
            ),
            (
                f"每 100 次浏览成交 {rate * 100:.1f} 次（{p_text(row['p'])}）。",
                f"{rate * 100:.1f} purchases per 100 views ({p_text(row['p'])}).",
            ),
            (
                "先用小流量加曝光，看转化率能不能保持。",
                "Give it more exposure in a small test and see if the rate holds.",
            ),
        )
    testable = [r for r in rows if r["journeys"] * base >= 10]
    if not weak and not strong and len(testable) >= 3:
        lowest = min(r["p"] for r in testable)
        add(
            "none",
            "category",
            ("类目之间的转化率看不出差别", "Categories do not differ in conversion"),
            (
                f"比较了 {len(testable)} 个类目，校正后最小的 {p_text(lowest)}。",
                f"{len(testable)} categories compared; smallest adjusted {p_text(lowest)}.",
            ),
        )


def _time(add, result: dict, settings: Settings) -> None:
    trends, recent = result["trends"], result["overview"]["recent"]
    for episode in sorted(trends["episodes"], key=lambda e: -abs(e["score"]))[:2]:
        zh, en = day_range(episode["start"], episode["end"])
        ratio = episode["ratio"]
        title = (
            (f"{zh}的购买会话是平时的 {ratio:.1f} 倍", f"Purchase sessions on {en} were {ratio:.1f} times normal")
            if ratio > 1
            else (f"{zh}的购买会话只有平时的 {percent(ratio)}", f"Purchase sessions on {en} were only {percent(ratio)} of normal")
        )
        add(
            "finding",
            "time",
            title,
            (
                "“平时”按前后各 15 天的中位数估算，已考虑周末差别。",
                "“Normal” is the median of the 15 days on either side, adjusted for weekends.",
            ),
            (
                "核对这几天的活动、节假日或系统故障，做同比环比时单独处理。",
                "Check for a promotion, a holiday or an outage, and treat these days separately in comparisons.",
            ),
        )
    growth, normal = recent and recent["change"]["orders"], trends["order_growth_normal_days"]
    if growth is not None and normal is not None and abs(growth - normal) >= 0.1 and abs(growth) >= settings.min_effect:
        days = recent["days"]
        more = ("多了", "up") if growth > 0 else ("少了", "down")
        rest = ("多", "up") if normal > 0 else ("少", "down")
        named = [day_range(e["start"], e["end"]) for e in trends["episodes"]]
        add(
            "finding",
            "time",
            (
                f"近 {days} 天购买会话{more[0]} {percent(abs(growth))}，去掉异常日后{rest[0]} {percent(abs(normal))}",
                f"Purchase sessions are {more[1]} {percent(abs(growth))} over {days} days, but {rest[1]} {percent(abs(normal))} without the unusual days",
            ),
            (
                f"和再往前 {days} 天相比。异常日是 {'、'.join(zh for zh, _ in named)}。",
                f"Compared with the {days} days before. The unusual days are {' and '.join(en for _, en in named)}.",
            ),
            ("汇报增长时用去掉异常日的数字。", "Report growth without the unusual days."),
            rank=4,
        )

    hours = trends["hours"]
    if hours["p"] < settings.alpha and hours["peak_share"] >= 0.125 * (1 + settings.min_effect):
        start = hours["peak_start"]
        span = f"{start}:00–{(start + 3) % 24}:00"
        add(
            "finding",
            "time",
            (
                f"下单高峰在 {span}，占全天购买会话的 {percent(hours['peak_share'])}",
                f"Purchase sessions peak at {span}, with {percent(hours['peak_share'])} of the day's purchase sessions",
            ),
            (
                f"如果各小时一样多，这 3 小时只会占 12.5%（{p_text(hours['p'])}）。",
                f"Three hours would hold 12.5% if all hours were equal ({p_text(hours['p'])}).",
            ),
            ("推送和客服排班向这个时段倾斜。", "Schedule push messages and support staff around it."),
        )
    elif sum(hours["orders"]) >= 120:
        add(
            "none",
            "time",
            ("看不出下单的小时规律", "No hourly pattern in orders"),
            (
                f"购买会话在 24 小时里的起伏没有达到显著水平（{p_text(hours['p'])}）。",
                f"The ups and downs over 24 hours are not significant ({p_text(hours['p'])}).",
            ),
        )

    weekend = trends["weekend"]
    if weekend["weekend_mean"] and weekend["weekday_mean"] and len(trends["dates"]) >= 21:
        change = weekend["weekend_mean"] / weekend["weekday_mean"] - 1
        if weekend["p"] < settings.alpha and abs(change) >= 0.1:
            word = ("多", "more") if change > 0 else ("少", "fewer")
            add(
                "finding",
                "time",
                (
                    f"周末的访问比工作日{word[0]} {percent(abs(change))}",
                    f"Weekends bring {percent(abs(change))} {word[1]} sessions than weekdays",
                ),
                (
                    f"日均会话 {weekend['weekend_mean']:,.0f} 对 {weekend['weekday_mean']:,.0f}，已去掉异常日（{p_text(weekend['p'])}）。",
                    f"{weekend['weekend_mean']:,.0f} against {weekend['weekday_mean']:,.0f} sessions a day, unusual days left out ({p_text(weekend['p'])}).",
                ),
            )
        elif weekend["p"] >= settings.alpha:
            add(
                "none",
                "time",
                ("周末和工作日看不出差别", "Weekends look like weekdays"),
                (
                    f"日均会话 {weekend['weekend_mean']:,.0f} 对 {weekend['weekday_mean']:,.0f}（{p_text(weekend['p'])}）。",
                    f"{weekend['weekend_mean']:,.0f} against {weekend['weekday_mean']:,.0f} sessions a day ({p_text(weekend['p'])}).",
                ),
            )


def _customers(add, result: dict, settings: Settings) -> None:
    curve = {row["age"]: row for row in result["retention"]["curve"]}
    segments = result["segments"]
    if 1 in curve and 7 in curve and curve[7]["users"] >= 100 and curve[1]["low"] > curve[7]["high"]:
        first, week = curve[1]["rate"], curve[7]["rate"]
        add(
            "finding",
            "retention",
            (
                f"新用户第二天回来的有 {percent(first)}，第 7 天剩 {percent(week)}",
                f"{percent(first)} of new users return the next day, {percent(week)} on day 7",
            ),
            (
                f"按 {curve[1]['users']:,} 个新用户计算，不含第一周就出现的老用户。",
                f"Based on {curve[1]['users']:,} new users; users already present in the first week are left out.",
            ),
            ("新人优惠放在首次访问后的 3 天内。", "Make the welcome offer within three days of the first visit."),
        )
    if segments["horizon_days"] < 3:
        return
    buyers = [r for r in segments["rows"] if r["key"] not in ("interested", "browsing") and r["later"]]
    top = next((r for r in buyers if r["key"] in ("champions", "active_regular")), None)
    if segments["backtest_p"] < settings.alpha and top:
        buyer_count = sum(r["users"] for r in segments["rows"] if r["key"] not in ("interested", "browsing"))
        past = sum(r["later"]["users"] for r in buyers)
        average = sum(r["later"]["rate"] * r["later"]["users"] for r in buyers) / past
        value = top["revenue_share"] if top["revenue_share"] is not None else top["order_share"]
        what = ("销售额", "revenue") if top["revenue_share"] is not None else ("购买会话", "orders")
        days = segments["horizon_days"]
        add(
            "finding",
            "segment",
            (
                f"{percent(top['users'] / buyer_count)} 的买家贡献了 {percent(value)} 的{what[0]}",
                f"{percent(top['users'] / buyer_count)} of buyers bring in {percent(value)} of {what[1]}",
            ),
            (
                f"他们是“{SEGMENT_NAMES[top['key']][0]}”。用 {days} 天前的数据分群再回头看，这群人之后 {days} 天的下单率是 "
                f"{percent(top['later']['rate'])}，所有买家平均 {percent(average)}。",
                f"These are the “{SEGMENT_NAMES[top['key']][1]}”. Segmenting with data from {days} days ago, "
                f"{percent(top['later']['rate'])} of them ordered in the next {days} days, against {percent(average)} of all buyers.",
            ),
            ("这群人优先给会员权益，不必靠折扣。", "Offer them membership benefits before discounts."),
            rank=4,
        )
    elif segments["backtest_p"] >= settings.alpha and sum(r["later"]["users"] for r in buyers) >= 100:
        add(
            "none",
            "segment",
            ("用户分群说明不了之后谁会买", "Segments do not tell who will buy next"),
            (
                f"用过去的数据分群，各群之后的下单率没有显著差别（{p_text(segments['backtest_p'])}）。",
                f"Segments built on past data show no significant difference in later orders ({p_text(segments['backtest_p'])}).",
            ),
        )


def _model(add, model: dict) -> None:
    if model["status"] != "ok":
        return
    chosen = next(m for m in model["models"] if m["name"] == model["chosen"])
    rule = next(m for m in model["models"] if m["name"] == "rule")
    interval = f"{chosen['auc_low']:.2f}–{chosen['auc_high']:.2f}"
    if model["useful"]:
        gap = model["beats_rule"]
        verdict = (
            (
                f"模型的 AUC 比它高 {gap['difference']:.2f}，差距可信",
                f"The model's AUC is {gap['difference']:.2f} higher, more than chance explains",
            )
            if gap["low"] > 0
            else (
                "模型和它的差距不显著，先用这条规则也可以",
                "The model is not significantly better, so this rule is a fair start",
            )
        )
        add(
            "finding",
            "model",
            (
                f"在此前 {model['lookback_days']} 天活跃的用户中，评分前 10% 覆盖了该组 {percent(chosen['top10_captured'])} 的买家",
                f"Among users active in the prior {model['lookback_days']} days, the top 10% by score included {percent(chosen['top10_captured'])} of buyers in that group",
            ),
            (
                f"同期全部买家 {model['all_test_buyers']:,} 人。测试组共 {model['test_users']:,} 人，其中 {model['test_buyers']:,} 人购买。AUC {chosen['auc']:.2f}（95% 区间 {interval}），在模型没见过的最后 {model['horizon_days']} 天上测得。"
                f"只按未付款商品数和最近访问排序，能覆盖 {percent(rule['top10_captured'])}。{verdict[0]}。",
                f"Of {model['all_test_buyers']:,} buyers overall, the test group included {model['test_buyers']:,} buyers among {model['test_users']:,} users. AUC {chosen['auc']:.2f} (95% interval {interval}), measured on the last {model['horizon_days']} days, which the model never saw. "
                f"Sorting by unpaid items and latest visit finds {percent(rule['top10_captured'])}. {verdict[1]}.",
            ),
            ("得分在 users.csv 里，可以直接导出名单。", "The scores are in users.csv, ready to use as a contact list."),
            rank=3,
        )
    else:
        add(
            "none",
            "model",
            ("行为记录预测不了谁会购买", "Past behavior does not predict who will buy"),
            (
                f"AUC {chosen['auc']:.2f}（95% 区间 {interval}），0.5 等于瞎猜。",
                f"AUC {chosen['auc']:.2f} (95% interval {interval}); 0.5 is a coin flip.",
            ),
        )
