"""Static SVG charts for the PDF reports, in the Archymedes house palette (archymedes-gtm md_print tokens).

Print figures: no hover layer. Bars <= 14px thick with a 4px rounded data-end, square at the baseline, 2px surface
gap between bars of a group; hairline recessive grid; a legend for >= 2 series plus a value at each bar tip
(one number); text in ink tokens, never in series colours. Validated pair: #2f6fd6 / #9a6400 (CVD dE 27.4).
"""

from __future__ import annotations

import html
from dataclasses import dataclass

INK, MUTED, HAIR, SURFACE = "#16181b", "#62666b", "#dcdfe2", "#ffffff"
SERIES = ("#2f6fd6", "#9a6400")  # blue, amber: validated adjacent pair on white
FONT = "Archivo, 'Helvetica Neue', Arial, sans-serif"
MONO = "'IBM Plex Mono', ui-monospace, monospace"


@dataclass
class Bar:
    value: float  # 0..1 for rates, or raw for counts
    label: str = ""  # text at the tip; defaults to the value
    lo: float | None = None  # CI lower (same scale)
    hi: float | None = None


def _esc(s: str) -> str:
    return html.escape(s, quote=True)


def _rounded_bar(x0: float, y: float, w: float, h: float, color: str) -> str:
    """Horizontal bar from x0 (baseline, square) to x0+w with a 4px rounded data-end."""
    if w <= 0.5:
        return f'<rect x="{x0:.1f}" y="{y:.1f}" width="1" height="{h:.1f}" fill="{color}"/>'
    r = min(4.0, h / 2, w)
    x1 = x0 + w
    return (
        f'<path d="M{x0:.1f},{y:.1f} H{x1 - r:.1f} Q{x1:.1f},{y:.1f} {x1:.1f},{y + r:.1f} V{y + h - r:.1f} '
        f'Q{x1:.1f},{y + h:.1f} {x1 - r:.1f},{y + h:.1f} H{x0:.1f} Z" fill="{color}"/>'
    )


def hbars(
    title: str,
    subtitle: str,
    rows: list[tuple[str, list[Bar]]],
    series: list[str],
    *,
    maximum: float = 1.0,
    pct: bool = True,
    ticks: tuple[float, ...] = (0, 0.25, 0.5, 0.75, 1.0),
    width: int = 640,
    note: str = "",
) -> str:
    """Grouped horizontal bars: one row per category, one bar per series. Returns an SVG <figure>."""
    label_w, right, top = 190, 70, 58 if len(series) > 1 else 40
    bar_h, gap, row_gap = 12, 2, 14
    group_h = len(series) * bar_h + (len(series) - 1) * gap
    plot_w = width - label_w - right
    height = top + len(rows) * (group_h + row_gap) + 34
    sx = lambda v: label_w + plot_w * max(0.0, min(v, maximum)) / maximum  # noqa: E731
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="100%" role="img" '
        f'aria-label="{_esc(title)}" style="font-family:{FONT}">'
    ]
    out.append(f'<text x="0" y="14" font-size="11.5" font-weight="600" fill="{INK}">{_esc(title)}</text>')
    if subtitle:
        out.append(f'<text x="0" y="29" font-size="9" fill="{MUTED}">{_esc(subtitle)}</text>')
    if len(series) > 1:
        lx = 0
        for i, name in enumerate(series):
            out.append(f'<rect x="{lx}" y="40" width="10" height="10" rx="2" fill="{SERIES[i]}"/>')
            out.append(f'<text x="{lx + 15}" y="49" font-size="9" fill="{INK}">{_esc(name)}</text>')
            lx += 24 + 6.2 * len(name)
    base_y = top + len(rows) * (group_h + row_gap)
    for tv in ticks:
        x = sx(tv)
        out.append(
            f'<line x1="{x:.1f}" y1="{top - 6}" x2="{x:.1f}" y2="{base_y:.1f}" stroke="{HAIR}" stroke-width="1"/>'
        )
        lab = f"{tv * 100:.0f}%" if pct else (f"{tv:g}")
        out.append(
            f'<text x="{x:.1f}" y="{base_y + 14:.1f}" font-size="8" text-anchor="middle" fill="{MUTED}" '
            f'font-family="{MONO}">{lab}</text>'
        )
    y = top
    for name, bars in rows:
        out.append(
            f'<text x="{label_w - 10}" y="{y + group_h / 2 + 3.5:.1f}" font-size="9.2" text-anchor="end" '
            f'fill="{INK}">{_esc(name)}</text>'
        )
        for i, b in enumerate(bars):
            by = y + i * (bar_h + gap)
            out.append(_rounded_bar(label_w, by, sx(b.value) - label_w, bar_h, SERIES[i % len(SERIES)]))
            end = sx(b.value)
            if b.lo is not None and b.hi is not None:
                x1, x2, cy = sx(b.lo), sx(b.hi), by + bar_h / 2
                out.append(
                    f'<line x1="{x1:.1f}" y1="{cy:.1f}" x2="{x2:.1f}" y2="{cy:.1f}" stroke="{INK}" stroke-width="1"/>'
                )
                for xx in (x1, x2):
                    out.append(
                        f'<line x1="{xx:.1f}" y1="{cy - 3:.1f}" x2="{xx:.1f}" y2="{cy + 3:.1f}" stroke="{INK}" stroke-width="1"/>'
                    )
                end = max(end, x2)
            text = b.label or (f"{b.value * 100:.0f}%" if pct else f"{b.value:g}")
            out.append(
                f'<text x="{end + 5:.1f}" y="{by + bar_h - 2.5:.1f}" font-size="8.4" fill="{INK}" '
                f'font-family="{MONO}">{_esc(text)}</text>'
            )
        y += group_h + row_gap
    out.append(
        f'<line x1="{label_w}" y1="{top - 6}" x2="{label_w}" y2="{base_y:.1f}" stroke="{MUTED}" stroke-width="1"/>'
    )
    out.append("</svg>")
    cap = f"<figcaption>{_esc(note)}</figcaption>" if note else ""
    return f'<figure class="chart">{"".join(out)}{cap}</figure>'


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / d
    return (max(0.0, c - h), min(1.0, c + h))


def rate_bar(k: int, n: int) -> Bar:
    lo, hi = wilson(k, n)
    return Bar(k / n if n else 0.0, f"{k}/{n}", lo, hi)
