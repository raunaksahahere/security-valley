"""CVSS v3.1 base scores, worked out from a vector so a report never states a made-up score.

Only the eight base metrics are read. The formula and rounding follow the CVSS v3.1
specification (FIRST), section 7 and appendix A.
"""

import math
import re


# The qualitative scale of CVSS v3.1, which is also how a severity maps to a score range.
RANGES = {
    "critical": "9.0 to 10.0",
    "high": "7.0 to 8.9",
    "medium": "4.0 to 6.9",
    "low": "0.1 to 3.9",
    "info": "none (0.0)",
}

_WEIGHTS = {
    "AV": {"N": 0.85, "A": 0.62, "L": 0.55, "P": 0.2},
    "AC": {"L": 0.77, "H": 0.44},
    "PR": {"N": 0.85, "L": 0.62, "H": 0.27},
    "UI": {"N": 0.85, "R": 0.62},
    "S": {"U": 0.0, "C": 0.0},
    "C": {"H": 0.56, "L": 0.22, "N": 0.0},
    "I": {"H": 0.56, "L": 0.22, "N": 0.0},
    "A": {"H": 0.56, "L": 0.22, "N": 0.0},
}
_ORDER = ("AV", "AC", "PR", "UI", "S", "C", "I", "A")
_VECTOR = re.compile(r"^CVSS:3\.[01]/(.+)$")


def normalise(vector: str) -> str:
    """The vector in its standard form. Raises ValueError for anything that is not one."""
    match = _VECTOR.match(vector.strip())
    if not match:
        raise ValueError("a CVSS vector starts with CVSS:3.1/, such as CVSS:3.1/AV:N/AC:L/...")
    metrics: dict[str, str] = {}
    for part in match.group(1).split("/"):
        name, _, value = part.partition(":")
        if name not in _WEIGHTS or value not in _WEIGHTS[name] or name in metrics:
            raise ValueError(f"'{part}' is not a CVSS v3.1 base metric")
        metrics[name] = value
    missing = [name for name in _ORDER if name not in metrics]
    if missing:
        raise ValueError(f"the CVSS vector is missing {', '.join(missing)}")
    return "CVSS:3.1/" + "/".join(f"{name}:{metrics[name]}" for name in _ORDER)


def _roundup(value: float) -> float:
    whole = round(value * 100_000)
    if whole % 10_000 == 0:
        return whole / 100_000
    return (math.floor(whole / 10_000) + 1) / 10.0


def score(vector: str) -> float:
    m = dict(part.split(":") for part in normalise(vector).split("/")[1:])
    changed = m["S"] == "C"
    privileges = _WEIGHTS["PR"][m["PR"]]
    if changed and m["PR"] in ("L", "H"):
        privileges = {"L": 0.68, "H": 0.5}[m["PR"]]
    iss = 1 - (
        (1 - _WEIGHTS["C"][m["C"]]) * (1 - _WEIGHTS["I"][m["I"]]) * (1 - _WEIGHTS["A"][m["A"]])
    )
    impact = 7.52 * (iss - 0.029) - 3.25 * (iss - 0.02) ** 15 if changed else 6.42 * iss
    if impact <= 0:
        return 0.0
    exploitability = (
        8.22
        * _WEIGHTS["AV"][m["AV"]]
        * _WEIGHTS["AC"][m["AC"]]
        * privileges
        * _WEIGHTS["UI"][m["UI"]]
    )
    total = impact + exploitability
    return _roundup(min(1.08 * total if changed else total, 10))


def rating(value: float) -> str:
    if value == 0:
        return "none"
    if value < 4:
        return "low"
    if value < 7:
        return "medium"
    if value < 9:
        return "high"
    return "critical"
