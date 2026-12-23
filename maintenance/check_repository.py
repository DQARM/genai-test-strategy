"""Check maintained source and local documentation. Never execute documentation examples."""
import ast
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

from markdown_it import MarkdownIt
import yaml

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = (
    "README.md", "AGENTS.md", "SKILL.md", "CONTRIBUTING.md", "CHANGELOG.md",
    "agents/openai.yaml", "assets/icon.svg", "scripts/qa_project.py", "scripts/test_qa_project.py",
    "scripts/test_same_source.py", "maintenance/source_checks.js", "references/same-source.md",
    "scripts/test_release.py", "maintenance/release_checks.js", "references/release-readiness.md",
    "scripts/test_doctor.py", "scripts/demo_counter.py", "references/records.md", "references/workflow.md",
    "references/migration.md", "references/report.md", "evals/evaluate.py", "evals/test_evaluate.py",
    "evals/README.md", "evals/suite.json", "evals/rubrics.json", "skills/genai-test-review/README.md",
    "skills/genai-test-review/SKILL.md", "skills/genai-test-review/agents/openai.yaml",
    "evals/discover.py", "evals/test_discover.py", "maintenance/discovery_checks.js",
    "evals/discovery/__init__.py", "evals/discovery/analysis.py", "evals/discovery/model.py",
    "evals/discovery/report.py", "evals/discovery/view.js", "evals/discovery/README.md",
    "evals/discovery/machine.py", "evals/discovery/sequence.py", "evals/discovery/sequence_report.py",
    "evals/discovery/sequence_view.js", "evals/discovery/sequence.md", "evals/test_sequence.py",
    "evals/discovery/gateway-sequence.json", "evals/discovery/dispatch-sequence.json",
    "maintenance/sequence_checks.js",
    "evals/risk_calibrate.py", "evals/test_risk_calibrate.py", "maintenance/risk_calibration_checks.js",
    "evals/discovery/protocol.py", "evals/discovery/calibration.py", "evals/discovery/calibration_demo.py",
    "evals/discovery/calibration_report.py", "evals/discovery/calibration_view.js", "evals/discovery/calibration.md",
    "evals/discovery/fees.json", "evals/discovery/network.json",
    "ROADMAP.md", "evals/test_risk_improve.py", "maintenance/risk_checks.js",
    "evals/improvement/planning.py", "evals/improvement/risk.py", "evals/improvement/risk_cmd.py",
    "evals/improvement/risk_lab.py", "evals/improvement/risk_report.py", "evals/improvement/risk.md",
    "evals/improvement/examples/gateway.json", "evals/improvement/examples/fees.json",
    "evals/improvement/examples/panel.json", "evals/improvement/examples/links.json",
    "evals/improvement/examples/sorter.json",
    "evals/improve.py", "evals/test_improve.py", "maintenance/improvement_checks.js",
    "evals/improvement/__init__.py", "evals/improvement/README.md", "evals/improvement/trial.py",
    "evals/improvement/repair.py", "evals/improvement/report.py",
    "evals/optimize.py", "evals/test_optimize.py", "maintenance/optimization_checks.js",
    "evals/optimization/__init__.py", "evals/optimization/experiment.py", "evals/optimization/solver.py",
    "evals/optimization/report.py", "evals/optimization/README.md", "evals/optimization/example.json",
    "evals/mutate.py", "evals/test_mutate.py", "maintenance/mutation_checks.js",
    "evals/mutation/__init__.py", "evals/mutation/products.py", "evals/mutation/report.py",
    "evals/mutation/design.txt", "evals/mutation/README.md", "evals/mutation/first.json",
    "evals/mutation/short.json", "evals/mutation/followup.json",
    "evals/mutation/briefs/fees.txt", "evals/mutation/briefs/sorter.txt",
    "evals/mutation/briefs/links.txt", "evals/mutation/briefs/panel.txt",
    "evals/calibrate.py", "evals/test_calibrate.py", "evals/calibration/README.md",
    "evals/calibration/cases.json", "evals/calibration/key.json", "maintenance/calibration_checks.js",
    "skills/genai-test-review/references/calibration.md", "maintenance/run_checks.py", "maintenance/check_repository.py", "maintenance/test_checks.py",
    "maintenance/browser_report.py", "maintenance/report_checks.js", "maintenance/requirements.txt",
    "maintenance/browser-requirements.txt", ".github/workflows/quality.yml",
)


def required_errors(root, files=REQUIRED):
    return [f"Missing or empty: {name}" for name in files
            if not (root / name).is_file() or not (root / name).stat().st_size]


def syntax_errors(paths):
    issues = []
    for path in paths:
        try:
            code = path.read_text(encoding="utf-8-sig")
            ast.parse(code, str(path), feature_version=(3, 10))
            compile(code, str(path), "exec")
        except (SyntaxError, ValueError, OSError) as exc:
            issues.append(f"{path}: {exc}")
    return issues


class HtmlReferences(HTMLParser):
    def __init__(self):
        super().__init__()
        self.anchors = set()
        self.urls = []

    def handle_starttag(self, tag, attrs):
        for key, val in attrs:
            if not val:
                continue
            if key == "id" or (tag == "a" and key == "name"):
                self.anchors.add(val)
            elif key in ("src", "href"):
                self.urls.append(val)


def parse_doc(path):
    data = path.read_text(encoding="utf-8-sig")
    refs = HtmlReferences()
    if path.suffix.lower() in (".html", ".htm"):
        refs.feed(data)
        return refs
    tokens = MarkdownIt("commonmark", {"html": True}).enable("table").parse(data)
    headings = set()
    for index, token in enumerate(tokens):
        if token.type == "heading_open":
            plain = "".join(x.content for x in tokens[index + 1].children if x.type in ("text", "code_inline"))
            slug = re.sub(r"[^\w -]", "", plain.lower()).replace(" ", "-")
            candidate, number = slug, 0
            while candidate in headings:
                number += 1
                candidate = f"{slug}-{number}"
            headings.add(candidate)
        if token.type == "html_block":
            refs.feed(token.content)
        for child in token.children or []:
            if child.type == "html_inline":
                refs.feed(child.content)
            elif child.type in ("image", "link_open"):
                refs.urls.append(child.attrGet("src" if child.type == "image" else "href"))
    refs.anchors.update(headings)
    return refs


def local_target(root, source, url):
    parts = urlsplit(url)
    if parts.scheme or parts.netloc:
        return None
    raw = unquote(parts.path, errors="strict")
    if not raw:
        path = source
    else:
        if "\\" in raw or Path(raw).is_absolute() or raw.startswith("/"):
            raise ValueError("expected a repository-relative path")
        path = source.parent
        for name in raw.split("/"):
            if name in ("", "."):
                continue
            if name == "..":
                if path == root:
                    raise ValueError("outside repository")
                path = path.parent
            else:
                if not path.is_dir() or not any(p.name == name for p in path.iterdir()):
                    raise ValueError("missing target or incorrect filename case")
                path = path / name
                if path.is_symlink():
                    raise ValueError("symlink target")
    return path, unquote(parts.fragment, errors="strict")


def check_links(root, docs):
    issues, links, anchors = [], 0, 0
    parsed = {path: parse_doc(path) for path in docs}
    for doc in docs:
        for url in parsed[doc].urls:
            try:
                target = local_target(root, doc, url)
                if target is None:
                    continue
                links += 1
                path, fragment = target
                if fragment:
                    anchors += 1
                    if path.is_dir():
                        path = path / "README.md"
                    if path.suffix.lower() in (".md", ".html", ".htm"):
                        if path not in parsed:
                            parsed[path] = parse_doc(path)
                        if fragment not in parsed[path].anchors:
                            raise ValueError(f"missing anchor #{fragment}")
            except (ValueError, OSError) as exc:
                issues.append(f"{doc.relative_to(root)} -> {url}: {exc}")
    return issues, links, anchors


def repository_files(root, glob):
    paths = list(root.glob(glob))
    for folder in ("references", "scripts", "skills", "evals", "maintenance"):
        paths.extend((root / folder).rglob(glob))
    return sorted(paths)


def main():
    errors = required_errors(ROOT)
    sources = repository_files(ROOT, "*.py")
    errors.extend(syntax_errors(sources))
    # Validation indexes are maintained. Captured responses and files are historical inputs.
    docs = repository_files(ROOT, "*.md") + sorted((ROOT / "validation").glob("*/README.md"))
    problems, links, anchors = check_links(ROOT, docs)
    errors.extend(problems)
    for folder in (ROOT, ROOT / "skills/genai-test-review"):
        manifest = folder / "agents/openai.yaml"
        config = yaml.safe_load(manifest.read_text(encoding="utf-8"))
        for key, name in config["interface"].items():
            if key in ("icon_small", "icon_large"):
                target = local_target(ROOT, manifest.parent.parent / "SKILL.md", name)
                if target is None or not target[0].is_file():
                    errors.append(f"{manifest}: missing {key}")
    print(json.dumps({"python_files": len(sources), "documents": len(docs),
                      "links": links, "fragments": anchors, "errors": errors}, ensure_ascii=False, indent=2))
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
