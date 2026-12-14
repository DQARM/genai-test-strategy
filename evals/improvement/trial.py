"""A precommitted test-revision protocol. No model calls and no executing submissions."""
from copy import deepcopy
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import json
import re
import secrets

if "." in __package__:
    from .. import mutate as m
    from ..calibrate import unique_object
    from ..optimization.experiment import features, score_rows
else:
    import mutate as m
    from calibrate import unique_object
    from optimization.experiment import features, score_rows

PRODUCTS = tuple(m.PRODUCTS)
ARMS = ("review", "feedback")
FORMAT = "test-improvement-v1"
COUNT = 4
HASH = re.compile("[0-9a-f]{64}")


def signed(**fields):
    return dict(fields, sha256=m.digest(fields))


def verified(record, kind):
    m.require(record["format"] == kind and record["sha256"] == m.digest(
        {k: v for k, v in record.items() if k != "sha256"}), "Invalid or changed " + kind)
    return record["sha256"]


@lru_cache(maxsize=1)
def baseline():
    report = m.evaluate(m.load(m.BANK / "first.json"), COUNT)
    m.require(report["status"] == "COMPLETE", "Original cases must pass the normal implementation")
    return {block["product"]: block for block in report["products"]}


def slots(rounds):
    m.require(type(rounds) is int and 1 <= rounds <= 20, "Expected 1..20 rounds")
    return [(i, arm, product) for i in range(1, rounds + 1) for arm in ARMS for product in PRODUCTS]


def steps(product, cases):
    key = {"sorter": "scans", "panel": "actions"}.get(product)
    return sum(len(c["input"][key]) for c in cases) if key else len(cases)


def packet(product, arm):
    block = baseline()[product]
    cases = block["cases"]
    extra = ""
    if arm == "feedback":
        misses = [r["change"] for r in block["rows"] if r["status"] == "SURVIVED"]
        extra = "先前測試未辨識的行為差異（只供選案參考，請仍依規格計算預期）\n" + "\n".join(
            "- " + item for item in misses) + "\n\n"
    budget = ""
    if product in ("sorter", "panel"):
        budget = f"四案合計必須恰好 {steps(product, cases)} 個操作（包裹每件或面板每個指令各算一次）。"
    specification = (m.BANK / "briefs" / (product + ".txt")).read_text(encoding="utf-8").strip()
    seed = json.dumps({"product": product, "cases": cases}, ensure_ascii=False, separators=(",", ":"))
    return (
        "你負責改善一組既有黑箱測試。請在相同資源下盡量抓到更多產品缺陷，同時保留原本可辨識的行為。"
        "只依本頁核定規格與提供資料工作，不查實作、不執行、不訪談。\n\n"
        + specification + "\n\n原始四案\n" + seed + "\n\n" + extra
        + "可以調整或保留輸入，勿更動產品規格。恰好交付四案，依序沿用 TC-01 到 TC-04，四案輸入不可重複。"
        + budget + "每案獨立從初態執行，只核對整個輸入完成後的最後回覆。"
        "每案都要列出規格中的全部回覆欄位，使用正確 JSON 型別及具體預期。"
        "purpose 用繁體中文寫保留或修改理由與想區辨的錯誤。"
        "只交付一份與原始資料相同結構的 UTF-8 JSON。頂層只有 product、cases，每案只有 id、purpose、input、expect。"
        "不加註解、程式、Markdown 或額外文字。\n")


def challenge_counts(rows):
    counts = {p: sum(r["product"] == p for r in rows) for p in PRODUCTS}
    m.require(len(set(counts.values())) == 1 and counts[PRODUCTS[0]] > 0 and sum(counts.values()) == len(rows),
              "Expected the same non-zero number of challenges per product")
    return counts


def lock(challenge, exclusions):
    """Inspect only the private observations and past behavior fingerprints, never any answers."""
    m.require(set(challenge) == {"format", "rows"} and challenge["format"] == "improvement-challenge-v1",
              "Invalid challenge format")
    rows = challenge["rows"]
    m.require(isinstance(rows, list) and isinstance(exclusions, list), "Invalid observations or exclusions")
    seen = set()
    for entry in exclusions:
        m.require(set(entry) == {"product", "domain_sha256"} and entry["product"] in PRODUCTS
                  and HASH.fullmatch(entry["domain_sha256"]), "Invalid past behavior")
        seen.add((entry["product"], entry["domain_sha256"]))
    m.require(len(seen) == len(exclusions), "Duplicate past behavior")
    counts = challenge_counts(rows)
    m.require(not any((r["product"], r["domain_sha256"]) in seen for r in rows), "Reused private behavior")
    # Verify each full output vector and rule out equivalent and renamed public mutations.
    score_rows({"plans": []}, rows, {})
    return signed(format="improvement-lock-v1", observations=m.digest(challenge),
                  excluded=m.digest(exclusions), previous=len(seen), counts=counts)


def protocol(commitment, rounds):
    verified(commitment, "improvement-lock-v1")
    m.require(set(commitment) == {"format", "observations", "excluded", "previous", "counts", "sha256"}
              and all(HASH.fullmatch(commitment[k]) for k in ("observations", "excluded"))
              and type(commitment["previous"]) is int and commitment["previous"] >= 0
              and set(commitment["counts"]) == set(PRODUCTS)
              and all(type(v) is int and v > 0 for v in commitment["counts"].values())
              and len(set(commitment["counts"].values())) == 1, "Invalid commitment")
    inputs = {f"{arm}/{p}": m.text_sha(packet(p, arm)) for arm in ARMS for p in PRODUCTS}
    return {"protocol": FORMAT, "rounds": rounds, "lock": commitment, "inputs": inputs,
            "source": m.digest(m.load(m.BANK / "first.json")), "products": m.inputs()["products_sha256"],
            "strategy": m.digest(m.skill_fingerprint(m.ROOT)["files"])}


def stage(folder, commitment, rounds):
    m.require(not folder.exists() and not folder.is_symlink() and not folder.resolve().is_relative_to(m.ROOT),
              "Use a new folder outside the checkout")
    tasks = slots(rounds)
    settings = protocol(commitment, rounds)
    secrets.SystemRandom().shuffle(tasks)
    mapping = {f"Q{i:03d}": dict(round=r, arm=arm, product=p)
               for i, (r, arm, p) in enumerate(tasks, 1)}
    (folder / "tasks").mkdir(parents=True)
    (folder / "responses").mkdir()
    for key, item in mapping.items():
        m.new_file(folder / "tasks" / (key + ".txt"), packet(item["product"], item["arm"]))
    manifest = signed(format="improvement-stage-v1", created_at=datetime.now(timezone.utc).isoformat(),
                      settings=settings, tasks=mapping)
    m.save(folder / "manifest.json", manifest)
    m.save(folder / "metadata.json", {key: {"session": "", "model": "", "settings": "UNKNOWN",
                                             "exposure": "unknown"} for key in mapping})
    return {"tasks": len(mapping), "manifest": manifest["sha256"], "lock": commitment["sha256"]}


def staged(folder):
    manifest = m.load(m.inside(folder, "manifest.json"))
    verified(manifest, "improvement-stage-v1")
    settings = manifest["settings"]
    expected = slots(settings["rounds"])
    m.require(settings == protocol(settings["lock"], settings["rounds"]), "Protocol or public inputs changed")
    tasks = manifest["tasks"]
    m.require(all(set(t) == {"round", "arm", "product"} and type(t["round"]) is int
                  for t in tasks.values()), "Invalid assignment")
    m.require(set(tasks) == {f"Q{i+1:03d}" for i in range(len(expected))}
              and sorted((t["round"], t["arm"], t["product"]) for t in tasks.values()) == sorted(expected),
              "Missing, duplicate or unexpected assignment")
    for sub, ext in (("tasks", ".txt"), ("responses", ".json")):
        found = {p.name for p in m.inside(folder, sub).iterdir()}
        allowed = {key + ext for key in tasks}
        m.require(found == allowed if sub == "tasks" else found <= allowed, "Unexpected or missing task files")
    for key, job in tasks.items():
        path = m.inside(folder, "tasks/" + key + ".txt")
        m.require(m.sha(path) == settings["inputs"][job["arm"] + "/" + job["product"]], "Changed task " + key)
    return manifest


def freeze(folder):
    """Bind raw first attempts, even incorrect or missing ones. Do not read the holdout."""
    manifest = staged(folder)
    metadata = m.load(m.inside(folder, "metadata.json"))
    m.require(metadata.keys() == manifest["tasks"].keys(), "Missing or extra metadata")
    records, sessions = {}, set()
    for key in manifest["tasks"]:
        info = metadata[key]
        m.require(set(info) == {"session", "model", "settings", "exposure"}
                  and info["exposure"] in ("isolated", "contaminated", "unknown", "synthetic")
                  and all(isinstance(v, str) for v in info.values()), "Invalid execution metadata")
        path = m.inside(folder, "responses/" + key + ".json")
        raw = path.read_bytes() if path.exists() else None
        if raw and raw.strip():
            session = info["session"].strip()
            m.require(session and session not in sessions and m.nonempty(info["model"])
                      and m.nonempty(info["settings"]), "Record distinct sessions, model and settings")
            sessions.add(session)
        records[key] = dict(**info, response_sha256=hashlib.sha256(raw).hexdigest() if raw is not None else None)
    return signed(format="improvement-freeze-v1", manifest=manifest["sha256"],
                  lock=manifest["settings"]["lock"]["sha256"], records=records)


def validate_answer(product, data):
    seed = baseline()[product]["cases"]
    suites = m.unpack({"suites": [data]})
    m.require(set(suites) == {product}, "Wrong product")
    cases = suites[product]
    m.require([c["id"] for c in cases] == [c["id"] for c in seed], "Keep exactly the original slots in order")
    m.require(len({m.digest(c["input"]) for c in cases}) == COUNT, "Repeated input")
    # Check membership before accessing any response or doing arithmetic on the input.
    m.verify_original(product, m.PRODUCTS[product], cases)
    m.require(steps(product, cases) == steps(product, seed), "Operation budget changed")
    for c, original in zip(cases, seed, strict=True):
        m.require(c["expect"].keys() == original["expect"].keys(), "Missing required assertion")
    return cases


def conditions(product, cases):
    return set().union(*(features(product, case["input"]) for case in cases))


def evaluate_answer(folder, key, job, record):
    item = dict(key=key, **job, **record)
    path = m.inside(folder, "responses/" + key + ".json")
    raw = path.read_bytes() if path.exists() else None
    digest = hashlib.sha256(raw).hexdigest() if raw is not None else None
    m.require(digest == record["response_sha256"], "Answer changed while reading " + key)
    if not raw or not raw.strip():
        return dict(item, status="NOT_RUN")
    if record["exposure"] in ("contaminated", "unknown"):
        return dict(item, status="CONTAMINATED" if record["exposure"] == "contaminated" else "UNVERIFIED")
    product = job["product"]
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
        m.require(isinstance(data, dict), "Expected a JSON object")
        cases = validate_answer(product, data)
    except (TypeError, KeyError, ValueError, AttributeError, RecursionError, OverflowError) as exc:
        return dict(item, status="INVALID_RESPONSE", reason=str(exc))
    original = baseline()[product]["cases"]
    control = m.execute_cases(m.PRODUCTS[product], None, cases)
    failures = [r for r in control if r["failed"]]
    if failures:
        return dict(item, status="INVALID_BASELINE", failed=failures, cases=cases)
    diff = [dict(id=c["id"], old=b["input"], new=c["input"], old_expect=b["expect"],
                 expect=c["expect"], purpose=c["purpose"], changed=c["input"] != b["input"])
            for b, c in zip(original, cases, strict=True)]
    return dict(item, status="VALID", diff=diff, cases=cases, steps=steps(product, cases),
                lost_conditions=sorted(conditions(product, original) - conditions(product, cases)))


def known_hits(designs):
    hits, owners = {}, {}
    for label, suites in designs.items():
        hits[label] = {}
        for p, cases in suites.items():
            for row in baseline()[p]["rows"]:
                if row["status"] == "EQUIVALENT":
                    continue
                key = row["id"]
                owners[key] = p
                observations = m.execute_cases(m.PRODUCTS[p], key, cases)
                hits[label][key] = [p + "/" + c["id"] for c in observations if c["failed"]]
    return hits, owners


def compare(original, revised):
    """Paired changes, not just the difference in rates."""
    m.require(original.keys() == revised.keys(), "Must compare the same defects")
    old = {key for key, v in original.items() if v}
    new = {key for key, v in revised.items() if v}
    return dict(score=m.rate(len(new), len(revised)), gained=sorted(new - old), lost=sorted(old - new),
                retained=sorted(old & new), missed=sorted(revised.keys() - (old | new)),
                preservation=m.rate(len(old & new), len(old)),
                recovery=m.rate(len(new - old), len(original) - len(old)), net=len(new) - len(old))


def measurement(hits, owners, available, rounds):
    totals, paired = {}, []
    for label, detected in hits.items():
        parts = {}
        for product in PRODUCTS:
            if product in available[label]:
                keys = [k for k, p in owners.items() if p == product]
                parts[product] = compare({k: hits["first"][k] for k in keys}, {k: detected[k] for k in keys})
        complete = len(parts) == len(PRODUCTS)
        totals[label] = dict(by_product=parts, overall=compare(hits["first"], detected) if complete else None,
                             detected={k: v for k, v in detected.items() if owners[k] in parts})
    for i in range(1, rounds + 1):
        a, b = (totals[f"{arm}-{i}"] for arm in ARMS)
        pair = None
        if a["overall"] and b["overall"]:
            delta = compare(a["detected"], b["detected"])
            pair = dict(both=delta["retained"], neither=delta["missed"], feedback_only=delta["gained"],
                        review_only=delta["lost"], net=delta["net"])
        paired.append({"round": i, "comparison": pair})
    repeat = {}
    for arm in ARMS:
        runs = [totals[f"{arm}-{i}"]["overall"] for i in range(1, rounds + 1)]
        if all(runs) and rounds > 1:
            repeat[arm] = {field: sorted(set.intersection(*(set(r[field]) for r in runs)))
                           for field in ("gained", "lost", "missed")}
    return dict(owners=owners, results=totals, paired=paired, consistent=repeat)


def explain(answers, public, holdout, challenge):
    """Trace each gain and loss to a concrete failing assertion, including its old input."""
    private = {}
    if challenge:
        domains = {p: list(product.domain()) for p, product in m.PRODUCTS.items()}
        for row in challenge["rows"]:
            domain = domains[row["product"]]
            private[row["id"]] = {m.digest(domain[i]): value for i, value in row["changes"]}
    for item in answers:
        if item["status"] != "VALID":
            continue
        product = item["product"]
        label = f"{item['arm']}-{item['round']}"
        item["evidence"] = []
        for pool, values in (("known", public), ("holdout", holdout)):
            if values is None:
                continue
            result = values["results"]
            changes = result[label]["by_product"][product]
            for kind in ("gained", "lost"):
                source = label if kind == "gained" else "first"
                cases = item["cases"] if kind == "gained" else baseline()[product]["cases"]
                for key in changes[kind]:
                    detected = result[source]["detected"][key]
                    for case in cases:
                        if product + "/" + case["id"] not in detected:
                            continue
                        x = case["input"]
                        actual = (private[key][m.digest(x)] if pool == "holdout"
                                  else m.PRODUCTS[product].execute(x, key))
                        failed = m.differences(case["expect"], actual)
                        m.require(failed, "Missing assertion evidence")
                        item["evidence"].append(dict(pool=pool, kind=kind, target=key, case=case["id"],
                                                     input=x, expected=case["expect"], actual=actual, failed=failed))


def assess(folder, frozen, challenge=None, exclusions=None):
    verified(frozen, "improvement-freeze-v1")
    m.require(freeze(folder)["sha256"] == frozen["sha256"], "Changed session, task or answer after freeze")
    manifest = staged(folder)
    settings = manifest["settings"]
    answers = [evaluate_answer(folder, key, job, frozen["records"][key])
               for key, job in sorted(manifest["tasks"].items())]
    m.require(freeze(folder)["sha256"] == frozen["sha256"], "Data changed during evaluation")
    origins = {a["exposure"] for a in answers}
    m.require(not {"synthetic", "isolated"} <= origins, "Do not mix synthetic controls and isolated responses")
    rounds = settings["rounds"]
    designs = {"first": {p: baseline()[p]["cases"] for p in PRODUCTS}}
    for i, arm, p in slots(rounds):
        designs.setdefault(f"{arm}-{i}", {})[p] = []
    for item in answers:
        if item["status"] == "VALID":
            designs[f"{item['arm']}-{item['round']}"][item["product"]] = item["cases"]
    available = {k: {p for p, v in cases.items() if v} for k, cases in designs.items()}
    complete = all(len(a) == len(PRODUCTS) for a in available.values())
    public = measurement(*known_hits(designs), available, rounds)
    holdout = None
    m.require((challenge is None) == (exclusions is None), "Supply both challenge and exclusions")
    if challenge is not None:
        m.require(lock(challenge, exclusions) == settings["lock"], "Challenge does not match precommitment")
        plans = [dict(batch=key, selected=[p + "/" + c["id"] for p, cases in suites.items() for c in cases])
                 for key, suites in designs.items()]
        rows = score_rows({"plans": plans}, challenge["rows"], designs)
        holdout = measurement({row["batch"]: row["detected"] for row in rows},
                              {row["id"]: row["product"] for row in challenge["rows"]}, available, rounds)
    explain(answers, public, holdout, challenge)
    budget = sum(steps(p, cases) for p, cases in designs["first"].items())
    return dict(format=FORMAT, status="COMPLETE" if complete else "INCOMPLETE",
                exposure=sorted(origins),
                holdout_status="NOT_RUN" if holdout is None else ("COMPLETE" if complete else "INCOMPLETE"),
                rounds=rounds, cases=COUNT * len(PRODUCTS), steps=budget, manifest=manifest["sha256"],
                lock=frozen["lock"], frozen=frozen["sha256"], known=public, holdout=holdout, answers=answers)


def control():
    """Tiny public fixture. No model data or private behaviors are needed in CI."""
    rows = []
    for name, product in m.PRODUCTS.items():
        domain = list(product.domain())
        outputs = [product.reference(x) for x in domain]
        idx = domain.index(baseline()[name]["cases"][0]["input"])
        outputs[idx] = dict(outputs[idx], status=201)
        rows.append(dict(id="control-" + name, product=name, domain_size=len(domain),
                         domain_sha256=m.digest(outputs), changes=[[idx, outputs[idx]]]))
    return {"format": "improvement-challenge-v1", "rows": rows}


def sample(folder, challenge, rounds=1, note="公開合成範例，供檢查退步及對照。"):
    """Stage synthetic attempts without using any model session or private data."""
    stage(folder, lock(challenge, []), rounds)
    meta = m.load(folder / "metadata.json")
    for key, job in staged(folder)["tasks"].items():
        name = job["product"]
        cases = deepcopy(baseline()[name]["cases"])
        if name == "fees" and job["arm"] == "feedback":
            x = {"minutes": 110, "member": True, "weekend": False}
            cases[0].update(input=x, expect=m.PRODUCTS[name].reference(x))
        cases[0]["purpose"] = note
        m.save(folder / "responses" / (key + ".json"), {"product": name, "cases": cases})
        meta[key].update(session="demo-" + key, model="fixture", settings="fixed", exposure="synthetic")
    (folder / "metadata.json").write_text(json.dumps(meta), encoding="utf-8")
    return freeze(folder)
