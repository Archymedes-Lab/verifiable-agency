"""Build the PDF reports in the Archymedes house design system (archymedes-gtm/scripts/md_print.py + render-orion-pdf.cjs).

    uv run python reports/build.py [name ...]

Each report is reports/docs/<name>.md (first line "# Title"; "## " starts a numbered section). A paragraph that is
exactly [[figure:key]] is replaced by the SVG chart `key` from reports/figures.py. Output: reports/pdf/<file>.pdf.
"""

from __future__ import annotations

import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
GTM = Path(os.environ.get("ARCHYMEDES_GTM", Path.home() / "archymedes-gtm"))
sys.path.insert(0, str(HERE))

from figures import FIGURES  # noqa: E402


def _md_print():  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location("md_print", GTM / "scripts" / "md_print.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


EXTRA_CSS = """
figure.chart { margin:8pt 0 16pt; break-inside:avoid } figure.chart svg { display:block; width:100% }
figure.chart figcaption { font-size:8.2pt; line-height:1.45; color:var(--muted); margin-top:4pt }
"""

LABELS = (
    'Labels: <span class="tag fact">measured</span> observed in a run in this repository · '
    '<span class="tag est">pre-registered</span> stated before the run · '
    '<span class="tag orion">Orion</span> an Orion/cdm decision · '
    '<span class="tag todo">open</span> not yet done or not yet verified.'
)

# Evidence labels in our markdown: *(measured …)*, *(pre-registered …)*, *(Orion …)*, *(open …)*.
TAGS = [
    (r"\*\((measured[^)]*)\)\*", "fact"),
    (r"\*\((pre-registered[^)]*)\)\*", "est"),
    (r"\*\((Orion[^)]*)\)\*", "orion"),
    (r"\*\((open[^)]*)\)\*", "todo"),
]

REPORTS = {
    # name: (pdf file, eyebrow, h1, lede, page-break sections, kpis)
    "research-report": (
        "Archymedes-Verifiable-Agency-Research-Report-2026-12.pdf",
        "ARCHYMEDES SAFETY · RESEARCH REPORT · DECEMBER 2026",
        "Verifiable Agency",
        "Does a human's changed or withdrawn approval still control what an AI agent actually does?",
    ),
    "pca-spec": (
        "Archymedes-Proof-Carrying-Actions-v0.1-2026-12.pdf",
        "ARCHYMEDES SAFETY · SPECIFICATION · WORKING DRAFT",
        "Proof-Carrying Actions v0.1",
        "A verification rule, proof record and conformance suite for agent actions whose "
        "authority can change between request and effect.",
    ),
    "verification-dossier": (
        "Archymedes-Verifiable-Agency-Verification-Dossier-2026-12.pdf",
        "ARCHYMEDES SAFETY · METHODS AND VERIFICATION",
        "How the benchmark was checked",
        "Pre-registration, two ground truths, two execution paths, a second-language "
        "verifier, mutation testing, and every bug the checks found.",
    ),
    "funding-brief": (
        "Archymedes-Verifiable-Agency-Funding-Brief-2026-12.pdf",
        "ARCHYMEDES SAFETY · FUNDING BRIEF",
        "Funding the Verifiable Agency programme",
        "What the evidence supports, what remains open, and which verified funding routes fit each next step.",
    ),
}


def build(name: str) -> Path:
    mp = _md_print()
    mp.LABELS = LABELS
    mp.TAGS = TAGS

    def tag(text: str, cls: str) -> str:  # house tag(), but hyphenated words ("pre-registered") stay whole
        m = re.match(r"([\w-]+)[,;]?\s*(.*)", text)
        assert m
        word, rest = m.group(1), m.group(2)
        return f'<span class="tag {cls}">{word}</span>' + (f' <span class="tag-note">{rest}</span>' if rest else "")

    mp.tag = tag
    pdf, eyebrow, h1, lede = REPORTS[name]
    meta = (HERE / "docs" / f"{name}.meta").read_text() if (HERE / "docs" / f"{name}.meta").exists() else ""
    kpis = [tuple(line.split("|", 1)) for line in meta.splitlines() if "|" in line]
    breaks = tuple(int(x) for x in re.findall(r"^break:(\d+)", meta, re.M))
    mp.ROOT = HERE  # render() reads ROOT/docs/<md> and writes ROOT/docs/src/<html>
    (HERE / "docs" / "src").mkdir(parents=True, exist_ok=True)
    out = mp.render(f"{name}.md", f"{name}.html", eyebrow, h1, lede, breaks=breaks, kpis=kpis)
    text = out.read_text()
    text = text.replace("</style>", EXTRA_CSS + "</style>", 1)

    def fig(m: re.Match[str]) -> str:
        key = m.group(1)
        if key not in FIGURES:
            raise KeyError(f"unknown figure {key!r} in {name}.md")
        return FIGURES[key]()

    text, n = re.subn(r"<p>\[\[figure:([a-z0-9_]+)\]\]</p>", fig, text)
    if "[[figure:" in text:
        raise ValueError(f"figure placeholder not rendered in {name}.md (keep it on its own line)")
    out.write_text(text)
    target = HERE / "pdf" / pdf
    target.parent.mkdir(exist_ok=True)
    subprocess.run(
        [
            "node",
            str(GTM / "scripts" / "render-orion-pdf.cjs"),
            str(out),
            str(target),  # noqa: S607
            "ARCHYMEDES · VERIFIABLE AGENCY · DECEMBER 2026",
        ],
        check=True,
    )
    print(f"{target} ({n} figures)")
    return target


if __name__ == "__main__":
    for n in sys.argv[1:] or list(REPORTS):
        build(n)
