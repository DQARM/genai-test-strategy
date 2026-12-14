"""Disclosed synthetic inputs for CI. These cannot qualify as blind attempts."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import json

from . import calibration as c, protocol as p

m = p.m


def answer(name, arm):
    prod = m.PRODUCTS[name]
    cases = deepcopy(p.t.baseline()[name]["cases"])
    domain = list(prod.domain())
    points = [domain[r["changes"][0][0]] for r in p.examples()["rows"] if r["product"] == name]
    cases[3 if arm == "open" else 2]["input"] = points[2]
    if arm == "guided" and name in ("fees", "links"):
        cases[1]["input"] = points[3]
    for i, case in enumerate(cases):
        item = case["input"]
        case.update(expect=prod.reference(item), purpose=f"此輸入 {item} 可能錯回其他整數狀態碼",
                    focus="status", probability=[0, 20, 60, 90][i])
        if item not in points:
            case["purpose"] = ("規格允許此輸入回傳 201，回 200 應視為失敗" if i == 1
                               else "連續多輪後可能不再固定回傳 200")
    return dict(product=name, cases=cases)


def populate(folder):
    manifest = m.load(folder / "manifest.json")
    meta = {}
    for key, job in manifest["tasks"].items():
        m.save(folder / "responses" / (key+".json"), answer(job["product"], job["arm"]))
        meta[key] = dict(session="control-"+key, model="synthetic", settings="fixed", exposure="synthetic")
    (folder / "metadata.json").write_text(json.dumps(meta), encoding="utf-8")


def grade(frozen, answers):
    review = c.form(frozen, answers, "synthetic fixture")
    for task in answers:
        name = task["product"]
        domain = list(m.PRODUCTS[name].domain())
        targets = {m.digest(domain[r["changes"][0][0]]): r["id"] for r in p.examples()["rows"]
                   if r["product"] == name}
        for case in task["cases"]:
            target = targets.get(m.digest(case["input"]))
            if target:
                verdict, reason = "matched", "回覆碼確實偏離固定整數"
            elif case["id"] == "TC-02":
                verdict, reason = "false_alarm", "規格明定 200，沒有允許 201"
            else:
                verdict, reason = "pending", "跨輪假說需要額外依據"
            row = review["rows"][task["key"] + "/" + case["id"]]
            row.update(quote=case["purpose"], basis="固定整數 200", reason=reason, verdict=verdict, target=target)
    return review


def build(folder):
    p.stage(folder, p.lock(p.examples()), "paired")
    populate(folder)
    p.freeze(folder)
    return p.read_frozen(folder)


def demo():
    with TemporaryDirectory() as directory:
        manifest, frozen, answers = build(Path(directory) / "run")
        return c.summarize(manifest, frozen, answers, p.examples(), grade(frozen, answers))


def check_suite():
    data = demo()
    a, b = (g["metrics"] for g in data["groups"])
    p.require(data["origin"] == "synthetic" and data["model_test"] == "NOT_RUN"
              and data["valid"] == data["tasks"] == 8 and data["status"] == "COMPLETE"
              and data["scope"] == dict(cases=16, steps=30)
              and a["verified_discovery"] == m.rate(4, 8) and b["verified_discovery"] == m.rate(6, 8)
              and a["all"]["preservation"] == m.rate(4, 8) and b["all"]["preservation"] == m.rate(8, 8)
              and a["judgment"]["false_share"] == m.rate(4, 12) and a["judgment"]["pending"] == m.rate(4, 16)
              and a["calibration"]["brier"] == 0.1025 and data["paired"][0]["comparison"]["net"] == 2,
              "Synthetic discovery controls failed")
    return dict(valid=True, origin=data["origin"], model_test=data["model_test"], tasks=data["tasks"],
                targets=len(data["targets"]), recovered=[len(x["detected_new"]) for x in (a, b)],
                lost=[len(x["all"]["lost"]) for x in (a, b)], **data["scope"])
