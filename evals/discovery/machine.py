"""Build a finite, context-preserving transition graph before reading either design."""
from collections import defaultdict, deque

from .model import digest, index, integer, meaningful, names, require, values_ok

FORMAT = "sequence-model-v1"
MAX_TARGETS = 20000
KINDS = ("normal", "reject", "failure", "recovery")
GROUPS = ("states", "transitions", "sequences", "failures", "recoveries", "observations")


def number(value):
    return integer(value) and value >= 0


def fields(row, required, optional=()):
    require(isinstance(row, dict) and set(required) <= row.keys() <= set(required) | set(optional),
            "Expected fields " + ", ".join(required))


def planned(probe, sources, *, rule):
    """A missing expected value is an unresolved rule, never a wildcard."""
    fields(probe, ["source"], ["value", "by_ms", "independent_of"] if rule
           else ["value", "at_ms", "uncertainty_ms"])
    src = probe["source"]
    require(meaningful(src) and src in sources, "Unknown observation source")
    if "value" in probe:
        require(values_ok({"reading": probe["value"]}), "Invalid reading")
    if rule:
        if "independent_of" in probe:
            other = names(probe["independent_of"], "independence references")
            require(set(other) <= sources.keys(), "Unknown reference source")
        if "by_ms" in probe:
            require(number(probe["by_ms"]), "Invalid time window")
    else:
        require("value" in probe, "Missing assertion value")
        for key in ("at_ms", "uncertainty_ms"):
            if key in probe:
                require(number(probe[key]), "Expected non-negative integer milliseconds")


class Machine:
    """Each case starts at reset. A context is a fixed guard for its entire lifetime."""

    def __init__(self, doc, depth):
        fields(doc, ["format", "product", "basis", "scope", "contexts", "initial", "states", "events",
                     "sources", "state_source", "transitions"], ["original", "proposed", "exclude"])
        require(doc["format"] == FORMAT and all(meaningful(doc[k]) for k in ("product", "basis", "scope")),
                "Invalid sequence model")
        require(type(depth) is int and 2 <= depth <= 4, "Depth must be 2, 3 or 4")
        self.depth = depth
        self.doc = doc
        self.initial = doc["initial"]
        self.contexts = names(doc["contexts"], "contexts")
        self.states = names(doc["states"], "states")
        self.events = names(doc["events"], "events")
        require(self.initial in self.states, "Unknown initial state")
        require(len(self.contexts) * len(self.states) * len(self.events) <= 4096,
                "More than 4096 context/state/event cells")
        self.sources = doc["sources"]
        require(isinstance(self.sources, dict) and 1 <= len(self.sources) <= 64, "Invalid observation sources")
        for name, src in self.sources.items():
            fields(src, ["kind", "group"])
            require(meaningful(name) and meaningful(src["group"]) and
                    src["kind"] in ("state", "ack", "effect", "fault", "measure"), "Invalid source")
        require(self.sources[doc["state_source"]]["kind"] == "state", "Specify a state source")
        self.reset = dict(source=doc["state_source"], value=self.initial)
        rule_keys = {"id", "from", "event", "contexts", "basis"}
        self.rules = index(doc["transitions"], rule_keys | {"to", "kind", "checks", "restore", "impact"},
                           "transitions")
        omit = index(doc.get("exclude", []), rule_keys, "exclusions")
        require(not self.rules.keys() & omit.keys(), "Overlapping IDs")
        self.gaps, self.excluded, self.aliases = [], [], []
        self.edges, self.by_id, self.omit = {}, {}, {}
        self.outgoing = defaultdict(list)
        self.targets = {g: {} for g in GROUPS}
        self.probes = {}
        self.count = 0
        for key, row in {**self.rules, **omit}.items():
            src, event = row["from"], row["event"]
            require(meaningful(key) and meaningful(row["basis"]) and src in self.states
                    and event in self.events, "Unknown state, event or basis " + key)
            contexts = names(row.get("contexts", self.contexts), "contexts")
            require(set(contexts) <= set(self.contexts), "Unknown guard")
            if key in self.rules:
                self.validate_rule(row)
            for ctx in contexts:
                loc = (ctx, src, event)
                require(loc not in self.edges and loc not in self.omit, "Conflicting rules or exclusions " + key)
                if key in omit:
                    self.omit[loc] = key
                    self.excluded.append(dict(context=ctx, rule=key, state=src, event=event, basis=row["basis"]))
                else:
                    self.edges[loc] = row
                    self.by_id[ctx, key] = row
                    self.outgoing[ctx, src].append(row)
        for (ctx, key), row in self.by_id.items():
            if "restore" in row:
                via = self.by_id.get((ctx, row["restore"]["via"]))
                require(via and via["kind"] == "recovery", "Unknown or incompatible recovery in " + key)
        for ctx in self.contexts:
            self.expand(ctx)

    def validate_rule(self, row):
        key, kind = row["id"], row["kind"]
        require(kind in KINDS and row["to"] in self.states, "Invalid transition " + key)
        checks = row.get("checks", {})
        require(isinstance(checks, dict) and len(checks) <= 32 and "state" not in checks,
                "Use up to 32 additional signals, state is automatic")
        for name, probe in checks.items():
            require(meaningful(name), "Invalid signal")
            planned(probe, self.sources, rule=True)
        self.probes[key] = {"state": dict(source=self.doc["state_source"], value=row["to"]), **checks}
        if "impact" in row:
            require(meaningful(row["impact"]), "Invalid impact")
        if "restore" in row:
            rule = row["restore"]
            fields(rule, ["via", "within"], ["clock", "by_ms"])
            if "by_ms" in rule or "clock" in rule:
                require(number(rule.get("by_ms")) and meaningful(rule.get("clock"))
                        and self.sources.get(rule["clock"], {}).get("kind") == "measure",
                        "Specify both a recovery window and its measurement clock")
            require(kind == "failure" and meaningful(rule["via"]) and number(rule["within"])
                    and 1 <= rule["within"] <= 32, "Invalid recovery contract " + key)

    def add(self, group, loc, path, **info):
        self.count += 1
        require(self.count <= MAX_TARGETS, "Too many sequence targets, narrow the scope or depth")
        self.targets[group][loc] = dict(id=f"S{self.count:05d}", context=loc[0], path=path, **info)

    def routes(self, ctx, start, recovery=None):
        """Shortest setup, or shortest recovery without an intervening fault or different recovery."""
        paths = {start: []}
        queue = deque([start])
        while queue:
            state = queue.popleft()
            path = paths[state]
            for edge in self.outgoing[ctx, state]:
                target = edge["to"]
                if recovery:
                    if edge["id"] == recovery["via"]:
                        return path + [edge["id"]]
                    if edge["kind"] in ("failure", "recovery") or len(path) + 1 >= recovery["within"]:
                        continue
                if target not in paths:
                    paths[target] = path + [edge["id"]]
                    queue.append(target)
        return None if recovery else paths

    def windows(self, ctx, edge, setup, chain):
        if len(chain) >= self.depth:
            return
        for nxt in self.outgoing[ctx, edge["to"]]:
            tail = chain + [nxt["id"]]
            self.add("sequences", (ctx, *tail), setup + tail, rules=tail)
            self.windows(ctx, nxt, setup, tail)

    def expand(self, ctx):
        setup = self.routes(ctx, self.initial)
        replies = defaultdict(list)
        for state in self.states:
            if state not in setup:
                self.gaps.append(dict(kind="UNREACHABLE", context=ctx, state=state,
                                      rules=[r["id"] for r in self.outgoing[ctx, state]]))
                continue
            self.add("states", (ctx, state), setup[state], state=state)
            for event in self.events:
                loc = ctx, state, event
                if loc not in self.edges and loc not in self.omit:
                    self.gaps.append(dict(kind="NO_RULE", context=ctx, state=state, event=event,
                                          path=setup[state]))
            for row in self.outgoing[ctx, state]:
                key = row["id"]
                path = setup[state] + [key]
                self.add("transitions", (ctx, key), path, rule=key)
                self.windows(ctx, row, setup[state], [key])
                kinds = set()
                for signal, probe in self.probes[key].items():
                    src = self.sources[probe["source"]]
                    kinds.add(src["kind"])
                    self.add("observations", (ctx, key, signal), path, rule=key, signal=signal, probe=probe)
                    if "value" not in probe:
                        self.gaps.append(dict(kind="NO_ORACLE", context=ctx, rule=key, signal=signal))
                    elif src["kind"] == "ack":
                        replies[probe["source"], signal, digest(probe["value"])].append(key)
                    if self.dependent(probe):
                        self.gaps.append(dict(kind="SHARED_SOURCE", context=ctx, rule=key, signal=signal))
                if row["kind"] == "failure":
                    self.add("failures", (ctx, key), path, rule=key)
                    if "fault" not in kinds:
                        self.gaps.append(dict(kind="NO_FAULT_PROBE", context=ctx, rule=key))
                    recovery = row.get("restore")
                    suffix = self.routes(ctx, row["to"], recovery) if recovery else None
                    if not suffix:
                        self.gaps.append(dict(kind="NO_ROUTE" if recovery else "NO_RESTORE",
                                              context=ctx, rule=key))
                    self.add("recoveries", (ctx, key), path + suffix if suffix else None, rule=key,
                             restore=recovery)
        for (source, signal, _), keys in replies.items():
            targets = sorted({self.rules[k]["to"] for k in keys})
            if len(targets) > 1:
                self.aliases.append(dict(context=ctx, source=source, signal=signal,
                                         value=self.probes[keys[0]][signal]["value"], states=targets, rules=keys))

    def dependent(self, probe):
        group = self.sources[probe["source"]]["group"]
        return any(group == self.sources[key]["group"] for key in probe.get("independent_of", []))
