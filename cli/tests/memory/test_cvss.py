import pytest

from securityvalley.memory import cvss
from securityvalley.memory.models import Finding


@pytest.mark.parametrize(
    ("vector", "expected"),
    [
        # Reference scores from the FIRST CVSS v3.1 calculator.
        ("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H", 9.8),
        ("CVSS:3.1/AV:N/AC:L/PR:L/UI:N/S:U/C:H/I:N/A:N", 6.5),
        ("CVSS:3.1/AV:N/AC:L/PR:N/UI:R/S:C/C:L/I:L/A:N", 6.1),
        ("CVSS:3.1/AV:N/AC:L/PR:L/UI:N/S:C/C:H/I:H/A:H", 9.9),
        ("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:N/A:N", 7.5),
        ("CVSS:3.1/AV:L/AC:H/PR:H/UI:R/S:U/C:L/I:N/A:N", 1.8),
        ("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:N/I:N/A:N", 0.0),
    ],
)
def test_scores_match_the_specification(vector: str, expected: float) -> None:
    assert cvss.score(vector) == expected


def test_ratings_follow_the_qualitative_scale() -> None:
    assert [cvss.rating(v) for v in (0, 0.1, 3.9, 4.0, 6.9, 7.0, 8.9, 9.0, 10)] == [
        "none", "low", "low", "medium", "medium", "high", "high", "critical", "critical",
    ]  # fmt: skip


def test_vectors_are_normalised_or_refused() -> None:
    assert (
        cvss.normalise("CVSS:3.0/A:N/I:N/C:H/S:U/UI:N/PR:N/AC:L/AV:N")
        == "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:N/A:N"
    )
    for bad in ("9.8", "CVSS:3.1/AV:N/AC:L", "CVSS:3.1/AV:X/AC:L/PR:N/UI:N/S:U/C:H/I:N/A:N",
                "CVSS:3.1/AV:N/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:N/A:N"):  # fmt: skip
        with pytest.raises(ValueError, match="CVSS"):
            cvss.normalise(bad)
    with pytest.raises(ValueError, match="CVSS"):
        Finding(title="t", severity="high", cvss="high")
