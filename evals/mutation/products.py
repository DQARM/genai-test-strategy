"""Pure, bounded synthetic products. One named first-order change per invocation.

The normal implementation and the mutant branches are executable code. The
reference functions use different derivations of the published requirements.
None of these functions consumes a designer's expected values.
"""
from dataclasses import dataclass
from itertools import product
from typing import Callable


@dataclass(frozen=True)
class Product:
    domain: Callable
    reference: Callable
    execute: Callable
    changes: dict[str, str]


def fee_domain():
    for minutes, member, weekend in product(range(121), (False, True), (False, True)):
        yield dict(minutes=minutes, member=member, weekend=weekend)


def fee_table(x):
    # Independently tabulated from F1, including the post-discount cap.
    n = sum(x["minutes"] >= first for first in (16, 46, 76, 106))
    prices = (0, 5, 15, 25, 25) if x["member"] and not x["weekend"] else (0, 10, 20, 25, 25)
    return dict(status=200, blocks=n, total=prices[n], free=n == 0)


def fees(x, change):
    excess = max(0, x["minutes"] - (14 if change == "F01" else 15))
    blocks = (excess + (0 if change == "F02" else 29)) // 30
    amount = blocks * 10
    if change == "F03":
        amount = min(amount, 25)
    if blocks and x["member"] and (not x["weekend"] or change == "F04"):
        amount -= 5 * (blocks if change == "F05" else 1)
    charge = min(amount, 26 if change == "F06" else 25)
    free = charge <= 0 if change == "F07" else charge == 0
    return dict(status=200, blocks=blocks, total=charge, free=free)


def sequence(field, symbols, limit):
    for length in range(1, limit + 1):
        for seq in product(symbols, repeat=length):
            yield {field: list(seq)}


def route_table(x):
    scans = x["scans"]
    target = {"BLUE": "NORTH", "GREEN": "SOUTH", "UNKNOWN": "HOLD"}[scans[-1]]
    return dict(status=200, event=len(scans), lane=target, sent=len(scans) - scans.count("UNKNOWN"))


def sorter(x, change):
    event, sent, lane = 0, 0, None
    for tag in x["scans"]:
        event += int(change != "S01" or tag != "UNKNOWN")
        previous = lane
        if tag == "BLUE":
            lane = "NORTH"
        elif tag == "GREEN":
            lane = "NORTH" if change == "S02" else "SOUTH"
        else:
            lane = "SOUTH" if change == "S03" else "HOLD"
        if lane != "HOLD" or change == "S04":
            sent += 1
        if change == "S05" and previous is not None:
            lane = previous
        if change == "S06" and previous == "HOLD":
            lane = "HOLD"
    count = event + 0 if change == "S07" else event
    return dict(status=200, event=count, lane=lane, sent=sent)


def link_domain():
    for rates in product(range(11), repeat=4):
        yield {"mbps": list(rates)}


def link_table(x):
    # Sort by rate, breaking ties by channel ID.
    rows = sorted((v, i) for i, v in enumerate(x["mbps"], 1))
    rate, first = rows[0]
    return dict(status=200, ok=rate >= 8, minimum=rate, slowest=first,
                below=sum(v in range(8) for v, _ in rows))


def links(x, change):
    rates = x["mbps"]
    low, index, bad = 11, 0, 0
    for i, rate in enumerate(rates, 1):
        if i == 4 and change == "L01":
            continue
        if rate < low or (change == "L02" and rate == low):
            low, index = rate, i
        if rate < (9 if change == "L03" else 8):
            bad += 1
    ok = sum(rates) >= 32 if change == "L04" else bad == 0
    if change == "L05":
        bad = int(bad > 0)
    if change == "L06":
        index -= 1
    if change == "L07":
        ok = bad < 1
    return dict(status=200, ok=ok, minimum=low, slowest=index, below=bad)


def panel_table(x):
    # P1 truth table, state index = 2 * displayed value + saved value.
    next_state = {"LOW": (0, 1, 0, 1), "HIGH": (2, 3, 2, 3),
                  "SAVE": (0, 0, 3, 3), "BOOT": (0, 3, 0, 3)}
    state = 0
    for action in x["actions"]:
        state = next_state[action][state]
    return dict(status=200, value=state // 2, saved=state % 2,
                dirty=state in (1, 2), boots=x["actions"].count("BOOT"))


def panel(x, change):
    value = saved = boots = 0
    for action in x["actions"]:
        if action in ("LOW", "HIGH"):
            value = int(action == "HIGH")
            if change == "P01":
                saved = value
        elif action == "SAVE":
            if change != "P02":
                saved = value
        elif action == "BOOT":
            if change == "P03":
                saved = 0
            if change != "P04":
                value = saved
            boots = 1 if change == "P05" else boots + 1
            if change == "P06":
                saved = 0
    dirty = saved != value if change == "P07" else value != saved
    return dict(status=200, value=value, saved=saved, dirty=dirty, boots=boots)


PRODUCTS = {
    "fees": Product(fee_domain, fee_table, fees, {
        "F01": "免費期間少一分鐘", "F02": "不足一段捨去", "F03": "折扣前先封頂",
        "F04": "週末也給會員折扣", "F05": "每段都扣折扣", "F06": "封頂多一元",
        "F07": "免費條件由等於零改為小於等於零"}),
    "sorter": Product(lambda: sequence("scans", ("BLUE", "GREEN", "UNKNOWN"), 3), route_table, sorter, {
        "S01": "未知標籤不配號", "S02": "綠標也往北", "S03": "未知標籤往南",
        "S04": "暫存件也計入送出數", "S05": "沿用上一件目的地", "S06": "暫存後的下一件仍暫存",
        "S07": "事件序號加零"}),
    "links": Product(link_domain, link_table, links, {
        "L01": "漏算第四路", "L02": "並列取最後一路", "L03": "門檻排除等號",
        "L04": "以四路總和取代逐路要求", "L05": "未達路數最多報一", "L06": "路號從零起算",
        "L07": "未達路數小於一即通過"}),
    "panel": Product(lambda: sequence("actions", ("LOW", "HIGH", "SAVE", "BOOT"), 4), panel_table, panel, {
        "P01": "調整立刻寫入儲存", "P02": "儲存操作無效", "P03": "重啟先清空儲存",
        "P04": "重啟沿用記憶體值", "P05": "重啟次數只記有無", "P06": "載入後清空儲存",
        "P07": "對調不等式左右運算元"}),
}
