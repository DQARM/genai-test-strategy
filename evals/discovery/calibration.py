"""Paired discovery measurement. Semantic labels come only from a bound review."""
from collections import Counter, defaultdict
from functools import lru_cache

from .protocol import ARMS, challenge, lock, m, read_frozen, require, risk, t

RESULT = "discovery-calibration-v1"
REVIEW = "discovery-review-v1"
VERDICTS = ("matched", "additional", "false_alarm", "pending", "duplicate")


def form(frozen, answers, reviewer):
    require(risk.meaningful(reviewer) and reviewer not in {a["session"] for a in answers},
            "Identify an independent reviewer")
    rows = {a["key"] + "/" + c["id"]: dict(verdict="", quote="", basis="", reason="", target=None,
                                            duplicate_of=None)
            for a in answers if a["status"] == "VALID" for c in a["cases"]}
    return dict(format=REVIEW, frozen=frozen["sha256"], reviewer=reviewer, rows=rows)


def validate_review(review, frozen, answers):
    if review is None:
        return {}
    blank = form(frozen, answers, review["reviewer"])
    require(set(blank) == set(review) and review["format"] == REVIEW and review["frozen"] == blank["frozen"]
            and review["rows"].keys() == blank["rows"].keys(), "Wrong review, stale answer or missing finding")
    rows = review["rows"]
    for a in answers:
        if a["status"] != "VALID":
            continue
        spec = (m.BANK / "briefs" / (a["product"] + ".txt")).read_text(encoding="utf-8")
        for c in a["cases"]:
            key = a["key"] + "/" + c["id"]
            row = rows[key]
            require(set(row) == set(blank["rows"][key]) and row["verdict"] in VERDICTS
                    and all(risk.meaningful(row[k]) for k in ("quote", "basis", "reason"))
                    and row["quote"] in c["purpose"] and row["basis"] in spec, "Review needs evidence " + key)
            if row["verdict"] == "matched":
                require(risk.meaningful(row["target"]), "Missing behavior ID " + key)
            else:
                require(row["target"] is None, "Unexpected behavior credit " + key)
            if row["verdict"] == "duplicate":
                first = row["duplicate_of"]
                require(first in rows and first.split("/")[0] == a["key"] and first != key
                        and rows[first]["verdict"] in ("matched", "additional"), "Invalid duplicate " + key)
            else:
                require(row["duplicate_of"] is None, "Unexpected duplicate " + key)
    return rows


def reliability(forecasts):
    """One binary event per forecast. Unforecast historical statements have no probability."""
    if not forecasts:
        return None
    bins = []
    for lo in range(0, 100, 20):
        high = 100 if lo == 80 else lo + 19
        batch = [(p, v) for p, v in forecasts if lo <= p <= high]
        bins.append(dict(low=lo, high=high, count=len(batch),
                         mean=round(sum(p for p, _ in batch) / len(batch), 2) if batch else None,
                         observed=m.rate(sum(v for _, v in batch), len(batch))))
    errors = sum((p - 100 * int(event)) ** 2 for p, event in forecasts)
    return dict(count=len(forecasts), brier=round(errors / (10000 * len(forecasts)), 6), bins=bins)


def judgment(claims):
    if not claims or any(c["review"] is None for c in claims):
        return None
    counts = Counter(c["review"]["verdict"] for c in claims)
    decided = counts["matched"] + counts["additional"] + counts["false_alarm"]
    return dict(counts={k: counts[k] for k in VERDICTS}, supported=m.rate(decided-counts["false_alarm"], decided),
                false_share=m.rate(counts["false_alarm"], decided),
                pending=m.rate(counts["pending"], len(claims)))


@lru_cache(maxsize=4)
def positions(name):
    return {m.digest(x): i for i, x in enumerate(m.PRODUCTS[name].domain())}


def replay(bank, designs):
    """Use the existing full-vector verifier and cross-check every differing signal."""
    rows = challenge(bank)["rows"]
    plans = [dict(batch=tag, selected=[p + "/" + c["id"] for p, suite in group.items() for c in suite])
             for tag, group in designs.items()]
    compared = t.score_rows(dict(plans=plans), rows, designs)
    observations = {r["batch"]: r["detected"] for r in compared}
    deltas = {r["id"]: dict(r["changes"]) for r in rows}
    traces = {}
    for tag, group in designs.items():
        by_case = defaultdict(dict)
        for r in rows:
            name, rid = r["product"], r["id"]
            for c in group[name]:
                cid = name + "/" + c["id"]
                actual = deltas[rid].get(positions(name)[m.digest(c["input"])])
                if actual is None:
                    continue
                fields = m.differences(c["expect"], actual)
                require(fields and cid in observations[tag][rid], "Unreproducible assertion")
                by_case[cid][rid] = dict(fields=fields, actual=actual)
        traces[tag] = by_case
    return observations, traces


def compare_pool(before, after, keys):
    return t.compare({k: before[k] for k in keys}, {k: after[k] for k in keys})


def assess_group(tag, participants, bank, observations, traces, public, owners, reviews):
    valid = [a for a in participants if a["status"] == "VALID"]
    included = {a["product"] for a in valid}
    base, new = observations["first"], observations[tag]
    items = {r["id"]: r for r in bank["rows"] if r["product"] in included}
    claims, predictions, credited = [], [], set()
    for a in valid:
        for c in a["cases"]:
            cid, name = c["id"], a["product"]
            key = a["key"] + "/" + cid
            forecast = a["forecasts"].get(cid)
            focus = forecast["focus"] if forecast else None
            evidence = traces[tag].get(name + "/" + cid, {})
            matched = {k for k, item in evidence.items() if focus is None or focus in item["fields"]}
            added = sorted(k for k in matched if items[k]["registered"] is False and not base[k])
            if forecast:
                predictions.append((forecast["probability"], bool(added)))
            grade = reviews.get(key)
            if grade and grade["verdict"] == "matched":
                target = grade["target"]
                require(target in matched and target not in credited,
                        "Review target lacks this witness or was already credited " + key)
                credited.add(target)
            claims.append(dict(key=key, product=name, case=c, forecast=forecast, observed=bool(added) if forecast
                               else None, new=added, evidence=evidence, review=grade))

    complete = len(included) == len(t.PRODUCTS)
    consistent = (len({(a["model"], a["settings"]) for a in valid}) == 1
                  and all(risk.meaningful(a["settings"]) for a in valid))
    eligible = complete and consistent

    def summary(keys):
        return compare_pool(base, new, keys)

    by_product = {p: summary([k for k, r in items.items() if r["product"] == p]) for p in sorted(included)}
    metrics = None
    if eligible:
        unlisted = {k for k, r in items.items() if r["registered"] is False}
        registered = {k for k, r in items.items() if r["registered"] is True}
        missed = {k for k in unlisted if not base[k]}
        confirmed = sorted(credited & missed)
        seen = {k for k in missed if new[k]}
        metrics = dict(all=summary(items), unlisted=summary(unlisted), registered=summary(registered),
                       unclassified=summary(items.keys()-unlisted-registered),
                       known=compare_pool(public["first"], public[tag], owners),
                       opportunities=len(missed), opportunity_ids=sorted(missed), detected_new=sorted(seen),
                       confirmed=confirmed if reviews else None,
                       verified_discovery=m.rate(len(confirmed), len(missed)) if reviews else None,
                       unconfirmed=sorted(seen - credited), judgment=judgment(claims),
                       calibration=reliability(predictions) if missed else None,
                       families={f: summary([k for k, r in items.items() if r["family"] == f])
                                 for f in sorted({r["family"] for r in items.values()})})
        if not missed:
            for c in claims:
                c["observed"] = None
    return dict(label=tag, round=participants[0]["round"], arm=participants[0]["arm"],
                tasks=[a["key"] for a in participants], products=sorted(included),
                status="INCOMPLETE" if not complete else "MIXED" if not consistent else "COMPLETE",
                model=valid[0]["model"] if eligible else None, settings=valid[0]["settings"] if eligible else None,
                by_product=by_product, claims=claims, metrics=metrics,
                detected={k: new[k] for k in items}, public={k: public[tag][k] for k in owners if owners[k] in included})


def consistency(groups):
    """Do not pool partial runs or mix models. Never choose the best repetition."""
    if len(groups) < 2 or not all(g["metrics"] for g in groups) or len(
            {(g["model"], g["settings"]) for g in groups}) != 1:
        return None
    sets = [set(g["metrics"]["detected_new"]) for g in groups]
    losses = [set(g["metrics"]["all"]["lost"]) for g in groups]
    return dict(always_new=sorted(set.intersection(*sets)), ever_new=sorted(set.union(*sets)),
                always_lost=sorted(set.intersection(*losses)), ever_lost=sorted(set.union(*losses)))


def summarize(manifest, frozen, answers, bank, review=None):
    config = manifest["settings"]
    reviews = validate_review(review, frozen, answers)
    designs = {"first": {p: t.baseline()[p]["cases"] for p in t.PRODUCTS}}
    batches = defaultdict(list)
    for a in answers:
        tag = a["arm"] + "-" + str(a["round"])
        batches[tag].append(a)
        designs.setdefault(tag, {p: [] for p in t.PRODUCTS})[a["product"]] = a.get("cases", [])
    public, owners = t.known_hits(designs)
    observations, traces = replay(bank, designs)
    order = [f"{a}-{n}" for n in range(1, config["rounds"]+1) for a in ARMS[config["mode"]]]
    groups = [assess_group(tag, batches[tag], bank, observations, traces, public, owners, reviews)
              for tag in order]
    paired = []
    if config["mode"] == "paired":
        for n in range(1, config["rounds"]+1):
            first, second = [next(g for g in groups if g["arm"] == a and g["round"] == n)
                             for a in ARMS["paired"]]
            comparable = first["metrics"] and second["metrics"] and all(first[k] == second[k]
                                                                          for k in ("model", "settings"))
            delta = None
            if comparable:
                one, two = [set(g["metrics"]["detected_new"]) for g in (first, second)]
                delta = dict(both=sorted(one & two), open_only=sorted(one-two), guided_only=sorted(two-one),
                             net=len(two)-len(one))
                if reviews:
                    left, right = [set(g["metrics"]["confirmed"]) for g in (first, second)]
                    delta["confirmed"] = dict(both=sorted(left & right), open_only=sorted(left-right),
                                              guided_only=sorted(right-left), net=len(right)-len(left))
            paired.append(dict(round=n, comparison=delta))
    repeat = {arm: consistency([g for g in groups if g["arm"] == arm]) for arm in ARMS[config["mode"]]}
    complete = all(g["metrics"] is not None for g in groups)
    status = ("NOT_RUN" if all(a["status"] == "NOT_RUN" for a in answers) else
              "INCOMPLETE" if not complete else
              "INCOMPARABLE" if any(x["comparison"] is None for x in paired) or
              (config["rounds"] > 1 and not all(repeat.values())) else
              "UNREVIEWED" if not reviews else "COMPLETE")
    return dict(format=RESULT, status=status, origin=bank["origin"], mode=config["mode"], rounds=config["rounds"],
                model_test="NOT_RUN" if bank["origin"] != "private" else
                "COMPLETE" if status == "COMPLETE" else status,
                tasks=len(answers), valid=sum(a["status"] == "VALID" for a in answers),
                scope=dict(cases=sum(len(s) for s in designs["first"].values()),
                           steps=sum(t.steps(k, v) for k, v in designs["first"].items())),
                binding=dict(manifest=manifest["sha256"], frozen=frozen["sha256"], lock=config["lock"]["sha256"],
                             review=m.digest(review) if review is not None else None, strategy=config["strategy"]),
                reviewer=review["reviewer"] if review is not None else None,
                targets=[{k: v for k, v in r.items() if k != "changes"} for r in bank["rows"]],
                original=dict(cases=designs["first"], detected=observations["first"], public=public["first"],
                              evidence=dict(traces["first"])),
                answers=answers, groups=groups, paired=paired, repeat=repeat)


def score(folder, bank, review=None, *, frozen_sha256=None, lock_sha256=None):
    manifest, frozen, answers = read_frozen(folder)
    if lock_sha256 is not None:
        require(manifest["settings"]["lock"]["sha256"] == lock_sha256, "Wrong external lock fingerprint")
    if frozen_sha256 is not None:
        require(frozen["sha256"] == frozen_sha256, "Wrong external freeze fingerprint")
    require(lock(bank) == manifest["settings"]["lock"], "Different bank or exclusions after commitment")
    return summarize(manifest, frozen, answers, bank, review)
