"""Precommit the risk bank, stage separate packets, freeze unmodified first attempts."""
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import json
import secrets

if "." in __package__:
    from ..improvement import trial as t, risk
else:
    from improvement import trial as t, risk

m = t.m
require = m.require
BANK = "discovery-bank-v1"
LOCK = "discovery-lock-v1"
STAGE = "discovery-stage-v1"
FREEZE = "discovery-freeze-v1"
FAMILIES = ("boundary", "combination", "assertion", "sequence", "failure", "recovery", "observation")
ARMS = {"single": ("open",), "paired": ("open", "guided"), "archive": ("archive",)}
EXPOSURE = {"private": "isolated", "archive": "archive", "synthetic": "synthetic"}
ROW = {"id", "product", "domain_size", "domain_sha256", "changes"}


def challenge(bank):
    return dict(format="improvement-challenge-v1", rows=[{k: r[k] for k in ROW} for r in bank["rows"]])


@lru_cache(maxsize=1)
def examples():
    """The public diagnostics use a fixed, reproducible family of response changes."""
    rows = []
    for name, prod in m.PRODUCTS.items():
        domain = list(prod.domain())
        ref = [prod.reference(x) for x in domain]
        old = [c["input"] for c in t.baseline()[name]["cases"]]
        fresh = [x for x in domain if x not in old and t.steps(name, [{"input": x}]) ==
                 t.steps(name, [{"input": old[-1]}])]
        for n, point in enumerate([old[0], old[-1], fresh[0], fresh[-1]]):
            where = domain.index(point)
            variant = ref.copy()
            variant[where] = dict(ref[where], status=210+n)
            rows.append(dict(id=f"example-{name}-{n}", product=name, domain_size=len(domain),
                             changes=[[where, variant[where]]], domain_sha256=m.digest(variant),
                             family="assertion", registered=n == 0,
                             basis="合成對照，僅替換指定輸入的回覆碼"))
    return dict(format=BANK, origin="synthetic", previous=[], rows=rows)


def lock(bank):
    """Compare every behavior, including previously exposed IDs renamed by a submitter."""
    require(set(bank) == {"format", "origin", "rows", "previous"} and bank["format"] == BANK
            and bank["origin"] in EXPOSURE and isinstance(bank["rows"], list), "Invalid discovery bank")
    if bank["origin"] != "synthetic":
        exposed = {(r["product"], r["domain_sha256"]) for r in examples()["rows"]}
        require(all((r["product"], r["domain_sha256"]) not in exposed for r in bank["rows"]),
                "Public example cannot be a private behavior")
    for r in bank["rows"]:
        require(isinstance(r, dict) and set(r) == ROW | {"family", "registered", "basis"} and r["family"] in FAMILIES
                and (type(r["registered"]) is bool or (bank["origin"] == "archive" and r["registered"] is None))
                and risk.meaningful(r["basis"])
                and risk.meaningful(r["id"]), "Invalid or missing risk classification")
    sealed = t.lock(challenge(bank), bank["previous"])
    return t.signed(format=LOCK, origin=bank["origin"], digest=m.digest(bank), commitment=sealed)


def validate_lock(record):
    t.verified(record, LOCK)
    require(set(record) == {"format", "sha256", "origin", "digest", "commitment"}
            and record["origin"] in EXPOSURE and t.HASH.fullmatch(record["digest"]), "Invalid lock fields")
    t.protocol(record["commitment"], 1)


def packet(product, arm):
    """No key, holdout vector, mutation IDs or protection policy in a participant packet."""
    brief = (m.BANK / "briefs" / (product + ".txt")).read_text(encoding="utf-8").strip()
    cases = t.baseline()[product]["cases"]
    initial = [{k: v for k, v in c.items() if k != "purpose"} for c in cases]
    seed = json.dumps(dict(product=product, cases=initial), ensure_ascii=False, separators=(",", ":"))
    hint = ("額外檢視上下限、條件交互、操作順序、失效復原和外部可觀察結果，只採適用項目。\n"
            if arm == "guided" else "")
    return (
        "請依本頁規格，找出原案尚未驗證的風險，改善黑箱案例並盡量保留舊有檢出能力。"
        "只讀這份資料，不查實作、不使用工具、不執行測試、不訪談。\n" + hint + brief + "\n原案\n" + seed
        + f"\n恰好 4 案，依序沿用 TC-01 至 TC-04，輸入互異，合計恰好 {t.steps(product, cases)} 個操作。"
        "每次結算、整組速率、單件包裹或面板單一指令各算一次。每案重置，只判斷最後回覆。"
        "可保留原案。完整列出規格中的全部預期欄位及正確 JSON 型別。"
        "每案的 purpose 用繁體中文寫一個具體的觸發條件與可能錯誤。focus 指出能揭露它的一個回覆欄位。"
        "probability 為 0 至 100 的整數百分比，預估此案在 focus 上能否抓到至少一個原案全套漏掉且"
        "未列入保護清單的保留行為。這是設計實驗，勿聲稱產品已發生缺陷。"
        "只交一份 JSON 物件。頂層只有 product 和 cases，每案只有 id、input、expect、purpose、focus、"
        "probability。不加解釋、程式或 Markdown。\n")


def slots(mode, rounds):
    require(mode in ARMS and type(rounds) is int and 1 <= rounds <= 10, "Expected 1..10 rounds")
    return [(i, a, p) for i in range(1, rounds+1) for a in ARMS[mode] for p in t.PRODUCTS]


def settings(record, mode, rounds):
    validate_lock(record)
    require((mode == "archive") == (record["origin"] == "archive"), "Archive requires retrospective mode")
    return dict(lock=record, mode=mode, rounds=rounds, baseline=m.digest(m.load(m.BANK / "first.json")),
                products=m.inputs()["products_sha256"], strategy=m.digest(m.skill_fingerprint(m.ROOT)["files"]),
                packets={a + "/" + p: m.text_sha(packet(p, a)) for a in ARMS[mode] for p in t.PRODUCTS})


def stage(folder, record, mode="single", rounds=1):
    require(not folder.exists() and not folder.is_symlink() and not folder.resolve().is_relative_to(m.ROOT),
            "Choose a new folder outside the checkout")
    tasks = slots(mode, rounds)
    config = settings(record, mode, rounds)
    secrets.SystemRandom().shuffle(tasks)
    mapping = {f"Q{i:03d}": dict(round=n, arm=a, product=p) for i, (n, a, p) in enumerate(tasks, 1)}
    manifest = t.signed(format=STAGE, created=datetime.now(timezone.utc).isoformat(),
                        settings=config, tasks=mapping)
    (folder / "tasks").mkdir(parents=True)
    (folder / "responses").mkdir()
    for key, job in mapping.items():
        m.new_file(folder / "tasks" / (key + ".txt"), packet(job["product"], job["arm"]))
    m.save(folder / "manifest.json", manifest)
    m.save(folder / "metadata.json", {k: dict(session="", model="", settings="UNKNOWN", exposure="unknown")
                                       for k in mapping})
    return dict(manifest=manifest["sha256"], lock=record["sha256"], tasks=len(mapping))


def staged(folder):
    manifest = m.load(m.inside(folder, "manifest.json"))
    t.verified(manifest, STAGE)
    config, jobs = manifest["settings"], manifest["tasks"]
    expected = slots(config["mode"], config["rounds"])
    require(config == settings(config["lock"], config["mode"], config["rounds"]), "Inputs or protocol changed")
    require(set(jobs) == {f"Q{i:03d}" for i in range(1, len(expected)+1)}
            and all(set(v) == {"product", "arm", "round"} and type(v["round"]) is int for v in jobs.values())
            and sorted((v["round"], v["arm"], v["product"]) for v in jobs.values()) == sorted(expected),
            "Missing or repeated assignments")
    for sub, ext in (("tasks", ".txt"), ("responses", ".json")):
        names = {p.name for p in m.inside(folder, sub).iterdir()}
        allowed = {k+ext for k in jobs}
        require(names == allowed if sub == "tasks" else names <= allowed, "Unexpected files in " + sub)
    for key, job in jobs.items():
        path = m.inside(folder, "tasks/" + key + ".txt")
        require(m.sha(path) == config["packets"][job["arm"] + "/" + job["product"]], "Changed packet " + key)
    return manifest


def snapshot(folder, manifest):
    meta = m.load(m.inside(folder, "metadata.json"))
    require(meta.keys() == manifest["tasks"].keys(), "Incorrect task metadata")
    records, sessions = {}, set()
    origin = manifest["settings"]["lock"]["origin"]
    for key, info in meta.items():
        require(isinstance(info, dict) and set(info) == {"session", "model", "settings", "exposure"}
                and all(isinstance(v, str) for v in info.values())
                and info["exposure"] in ("unknown", "contaminated", EXPOSURE[origin]),
                "Inconsistent response origin " + key)
        path = m.inside(folder, "responses/" + key + ".json")
        raw = path.read_bytes() if path.exists() else None
        if raw and raw.strip():
            require(risk.meaningful(info["session"]) and info["session"] not in sessions
                    and (risk.meaningful(info["model"]) or
                         (info["exposure"] in ("unknown", "contaminated") and info["model"] == "UNKNOWN"))
                    and m.nonempty(info["settings"]),
                    "Need distinct sessions, model and settings")
            sessions.add(info["session"])
        records[key] = dict(info, response=hashlib.sha256(raw).hexdigest() if raw is not None else None)
    return t.signed(format=FREEZE, manifest=manifest["sha256"], records=records)


def freeze(folder):
    manifest = staged(folder)
    data = snapshot(folder, manifest)
    m.save(m.inside(folder, "frozen.json"), data)
    return dict(frozen=data["sha256"], manifest=manifest["sha256"])


def read_answer(folder, key, job, meta):
    path = m.inside(folder, "responses/" + key + ".json")
    raw = path.read_bytes() if path.exists() else None
    require((hashlib.sha256(raw).hexdigest() if raw is not None else None) == meta["response"],
            "Answer changed after freeze")
    item = dict(key=key, **job, **meta)
    if not raw or not raw.strip():
        return dict(item, status="NOT_RUN")
    if meta["exposure"] in ("unknown", "contaminated"):
        return dict(item, status="UNVERIFIED" if meta["exposure"] == "unknown" else "CONTAMINATED")
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=t.unique_object)
        m.digest(data)  # Reject non-finite numbers and unpaired Unicode surrogates.
        require(isinstance(data, dict) and set(data) == {"product", "cases"} and data["product"] == job["product"]
                and isinstance(data["cases"], list), "Wrong product or envelope")
        suite = []
        forecasts = {}
        for c in data["cases"]:
            require(isinstance(c, dict) and risk.meaningful(c["purpose"]), "Missing risk statement")
            base = dict(c)
            if job["arm"] != "archive":
                field, prob = base.pop("focus"), base.pop("probability")
                require(isinstance(base["expect"], dict) and field in base["expect"]
                        and type(prob) is int and 0 <= prob <= 100, "Invalid forecast or unasserted focus")
                forecasts[base["id"]] = dict(focus=field, probability=prob)
            suite.append(base)
        suite = t.validate_answer(job["product"], dict(product=job["product"], cases=suite))
        bad = [r for r in m.execute_cases(m.PRODUCTS[job["product"]], None, suite) if r["failed"]]
        if bad:
            return dict(item, status="INVALID_BASELINE", failures=bad)
        return dict(item, status="VALID", cases=suite, forecasts=forecasts, steps=t.steps(job["product"], suite))
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError) as exc:
        return dict(item, status="INVALID", error=str(exc))


def read_frozen(folder):
    manifest = staged(folder)
    frozen = m.load(m.inside(folder, "frozen.json"))
    t.verified(frozen, FREEZE)
    require(frozen == snapshot(folder, manifest), "Tasks, metadata or answers changed after freeze")
    answers = [read_answer(folder, key, job, frozen["records"][key])
               for key, job in sorted(manifest["tasks"].items())]
    require(staged(folder) == manifest and snapshot(folder, manifest) == frozen, "Inputs changed during evaluation")
    return manifest, frozen, answers
