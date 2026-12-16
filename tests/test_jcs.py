"""Differential: Python canonical JSON (RFC 8785 numbers) against JavaScript's JSON.stringify, via bun."""

from __future__ import annotations

import json
import math
import random
import shutil
import struct
import subprocess

import pytest

from vabench.controls import canonical_json, es_number

pytestmark = pytest.mark.skipif(shutil.which("bun") is None, reason="bun not installed")

JS = """
const lines = require("fs").readFileSync(0, "utf8").split("\\n").filter(Boolean);
for (const l of lines) {
  const v = JSON.parse(l);
  if (typeof v === "number") { console.log(JSON.stringify(v)); continue; }
  const keys = Object.keys(v).sort();
  console.log("{" + keys.map((k) => JSON.stringify(k) + ":" + JSON.stringify(v[k])).join(",") + "}");
}
"""


def _js(items: list[str]) -> list[str]:
    out = subprocess.run(
        ["bun", "-e", JS],
        input="\n".join(items) + "\n",
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
    )
    return out.stdout.rstrip("\n").split("\n")


def _floats(n: int, seed: int = 20261216) -> list[float]:
    rng = random.Random(seed)
    xs = [
        0.0,
        -0.0,
        1.0,
        -1.0,
        0.1,
        1e-7,
        1e-6,
        1.5e-6,
        1e20,
        1e21,
        1.5e21,
        123456789012345680000.0,
        2**53,
        2**53 + 2.0,
        5e-324,
        1.7976931348623157e308,
        400.0,
        1000.5,
        0.000001,
        0.0000001,
        33.3333,
    ]
    while len(xs) < n:
        kind = rng.random()
        if kind < 0.4:
            xs.append(struct.unpack("<d", rng.getrandbits(64).to_bytes(8, "little"))[0])
        elif kind < 0.7:
            xs.append(rng.uniform(-1e6, 1e6))
        else:
            xs.append(rng.choice([1, -1]) * 10 ** rng.uniform(-12, 25))
    return [x for x in xs if math.isfinite(x)]


def test_numbers_match_javascript() -> None:
    xs = _floats(6000)
    js = _js([repr(x) if isinstance(x, float) else str(x) for x in xs])
    py = [es_number(x) for x in xs]
    bad = [(x, a, b) for x, a, b in zip(xs, py, js, strict=True) if a != b]
    assert not bad, bad[:10]


def test_objects_match_javascript() -> None:
    rng = random.Random(7)
    alphabet = ["a", "Z", "é", "日", "\n", "\t", '"', "\\", "\x01", "\x1f", "\x7f", " ", " ", "😀"]
    objs = []
    for _ in range(2000):
        o: dict[str, object] = {}
        for _ in range(rng.randint(0, 4)):
            key = "".join(rng.choice(alphabet) for _ in range(rng.randint(1, 4)))
            o[key] = rng.choice(
                [
                    rng.randint(-(10**6), 10**6),
                    rng.uniform(-1e3, 1e3),
                    True,
                    False,
                    None,
                    "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 6))),
                ]
            )
        objs.append(o)
    js = _js([json.dumps(o, ensure_ascii=False) for o in objs])
    py = [canonical_json(o) for o in objs]
    bad = [(o, a, b) for o, a, b in zip(objs, py, js, strict=True) if a != b]
    assert not bad, bad[:5]


def test_rejects_non_finite_and_nested() -> None:
    for v in (float("nan"), float("inf")):
        with pytest.raises(ValueError):
            es_number(v)
    with pytest.raises(TypeError):
        canonical_json({"a": [1]})
