"""Validate an independent, finite decision table before looking at either suite."""
from bisect import bisect_right
from itertools import product
import math

if "." in __package__:
    from ..calibrate import digest, require
    from ..improvement.risk import concrete, meaningful
    from ..optimization.solver import index
else:
    from calibrate import digest, require
    from improvement.risk import concrete, meaningful
    from optimization.solver import index

FORMAT = "discovery-model-v1"
MAX_CELLS = 4096
MAX_CASES = 5000
MAX_ROWS = 50000
# The offline report is opened in JavaScript as well as Python.
MAX_INT = 2**53 - 1


def integer(n):
    return type(n) is int and abs(n) <= MAX_INT


def names(items, label):
    require(isinstance(items, list) and 1 <= len(items) <= 64 and all(meaningful(k) for k in items)
            and len(set(items)) == len(items), "Invalid or duplicate " + label)
    return items


def values_ok(data):
    """Explicit JSON types, including nested checks. Missing expectations are not wildcards."""
    def safe(v):
        if isinstance(v, dict):
            return all(safe(item) for item in v.values())
        if isinstance(v, list):
            return all(safe(item) for item in v)
        return type(v) is not int or integer(v)

    return isinstance(data, dict) and all(meaningful(k) and concrete(v) and safe(v) for k, v in data.items())


class Factor:
    """A categorical value or a discrete integer interval with inclusive lower cuts."""

    def __init__(self, name, spec):
        require(isinstance(spec, dict) and meaningful(name), "Invalid factor")
        self.name = name
        self.numeric = "values" not in spec
        if not self.numeric:
            require(spec.keys() == {"values"} and isinstance(spec["values"], list)
                    and 1 <= len(spec["values"]) <= MAX_CELLS, "Invalid levels of " + name)
            self.levels = spec["values"]
            require(all(type(x) is bool or integer(x) or meaningful(x) for x in self.levels),
                    "Use concrete categorical values for " + name)
            self.size = len(self.levels)
        else:
            require(spec.keys() == {"min", "max", "step", "cuts", "unit"} and meaningful(spec["unit"]),
                    "Declare min, max, step, cuts and unit for " + name)
            self.low, self.high, self.step = spec["min"], spec["max"], spec["step"]
            cuts = spec["cuts"]
            require(all(integer(v) for v in (self.low, self.high, self.step)) and self.step > 0
                    and self.low <= self.high and self.valid(self.high), "Invalid integer grid for " + name)
            require(isinstance(cuts, list) and len(cuts) < MAX_CELLS
                    and all(self.valid(v) and v > self.low for v in cuts)
                    and cuts == sorted(set(cuts)), "Cuts must be increasing grid points for " + name)
            self.levels = [self.low, *cuts]
            self.size = (self.high - self.low) // self.step + 1
        self.positions = {(type(v), v): j for j, v in enumerate(self.levels)}
        require(len(self.positions) == len(self.levels), "Duplicate level in " + name)

    def valid(self, value):
        return integer(value) and self.low <= value <= self.high and (value - self.low) % self.step == 0

    def level(self, value):
        require(type(value) in (str, int, bool) and (type(value), value) in self.positions,
                "Unknown level or partition start for " + self.name)
        return self.positions[type(value), value]

    def locate(self, value):
        if not self.numeric:
            return self.level(value)
        require(self.valid(value), "Outside the declared grid for " + self.name)
        return bisect_right(self.levels, value) - 1

    def last(self, i):
        return self.levels[i + 1] - self.step if i + 1 < len(self.levels) else self.high

    def width(self, i):
        return 1 + (self.last(i) - self.levels[i]) // self.step if self.numeric else 1

    def probes(self, i, depth):
        lo, hi = self.levels[i], self.last(i)
        points = {lo, hi}
        if depth == 3 and hi > lo:
            points.update((lo + self.step, hi - self.step))
        return sorted(points)


class Space:
    """Expand equivalence classes, never the potentially huge raw integer product."""

    def __init__(self, doc):
        allowed = {"format", "product", "scope", "basis", "factors", "outputs", "rules", "exclude",
                   "original", "proposed", "watch"}
        require(isinstance(doc, dict) and doc.keys() <= allowed and doc["format"] == FORMAT
                and all(meaningful(doc[k]) for k in ("scope", "basis", "product")), "Invalid discovery model")
        self.outputs = names(doc["outputs"], "outputs")
        self.watch = None
        if "watch" in doc:
            self.watch = set(names(doc["watch"], "watch"))
            require(self.watch <= set(self.outputs), "Unknown watch field")
        specs = doc["factors"]
        require(isinstance(specs, dict) and 1 <= len(specs) <= 12, "Expected 1 to 12 factors")
        self.axes = [Factor(k, v) for k, v in specs.items()]
        self.keys = [a.name for a in self.axes]
        self.size = math.prod(a.size for a in self.axes)
        count = math.prod(len(a.levels) for a in self.axes)
        require(count <= MAX_CELLS, "Over 4096 cells, split the model without dropping constraints")
        rules = index(doc["rules"], {"id", "basis", "when", "expect"}, "rules")
        exclusions = index(doc.get("exclude", []), {"id", "basis", "when"}, "exclusions")
        require(not rules.keys() & exclusions.keys(), "Repeated rule or exclusion ID")
        require(count * (len(rules) + len(exclusions)) <= 500000, "Too many rule comparisons")
        selectors = {}
        for key, row in {**rules, **exclusions}.items():
            when = row["when"]
            require(meaningful(row["basis"]) and meaningful(key) and isinstance(when, dict)
                    and when.keys() <= set(self.keys), "Invalid selector or missing basis " + key)
            if key in rules:
                expect = row["expect"]
                require(values_ok(expect) and expect and expect.keys() <= set(self.outputs),
                        "Expected declared fields in " + key)
            else:
                require(when, "Cannot exclude everything with an empty selector")
            parts = {}
            for i, axis in enumerate(self.axes):
                if axis.name in when:
                    raw = when[axis.name]
                    items = raw if isinstance(raw, list) else [raw]
                    levels = {axis.level(v) for v in items}
                    require(levels and len(levels) == len(items), "Empty or duplicate selector in " + key)
                    parts[i] = levels
            selectors[key] = parts

        self.cells, self.excluded = {}, {}
        self.feasible = 0
        for number, loc in enumerate(product(*(range(len(a.levels)) for a in self.axes)), 1):
            keys = [key for key, cond in selectors.items() if all(loc[i] in vals for i, vals in cond.items())]
            item = dict(id=f"C{number:04d}", levels=self.labels(loc), size=math.prod(
                a.width(j) for a, j in zip(self.axes, loc)))
            blocked = [k for k in keys if k in exclusions]
            if blocked:
                self.excluded[loc] = dict(item, exclusions=blocked)
                continue
            self.feasible += item["size"]
            expected, conflicts, sources = {}, set(), {}
            for key in keys:
                for field, value in rules[key]["expect"].items():
                    sources.setdefault(field, []).append(key)
                    if field in expected and digest(value) != digest(expected[field]):
                        conflicts.add(field)
                    expected[field] = value
            for field in conflicts:
                del expected[field]
            self.cells[loc] = dict(item, expect=expected, sources=sources, conflicts=sorted(conflicts),
                                   unknown=sorted(set(self.outputs) - sources.keys()))

    def labels(self, loc):
        return {a.name: a.levels[j] for a, j in zip(self.axes, loc)}

    def audit(self, suite):
        require(isinstance(suite, list) and len(suite) <= MAX_CASES, "Expected up to 5000 cases per suite")
        pool = index(suite, {"id", "input", "expect", "purpose"}, "cases")
        result = {}
        for cid, row in pool.items():
            x, expect = row["input"], row.get("expect", {})
            require(meaningful(cid) and isinstance(x, dict) and x.keys() == set(self.keys)
                    and isinstance(row.get("purpose", ""), str), "Incomplete case or extra factors " + cid)
            require(values_ok(expect) and expect.keys() <= set(self.outputs), "Invalid assertion in " + cid)
            loc = tuple(a.locate(x[a.name]) for a in self.axes)
            require(loc in self.cells, "Case " + cid + " is explicitly excluded from this model")
            cell = self.cells[loc]
            known = cell["expect"]
            checked = [k for k, v in known.items() if k in expect and digest(v) == digest(expect[k])]
            missing = [k for k in known if k not in expect]
            mismatch = [k for k in known if k in expect and k not in checked]
            result[cid] = dict(row, expect=expect, cell=cell["id"], checked=checked, missing=missing,
                               mismatch=mismatch, unresolved=cell["conflicts"] + cell["unknown"],
                               complete=len(checked) == len(self.outputs))
        return result
