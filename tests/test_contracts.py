from dataclasses import replace

import pytest

from flowwatch.contracts import Query, validate

Q = Query(
    "00000000-0000-0000-0000-000000000001",
    "00000000-0000-0000-0000-000000000002",
    "2026-01",
    "2026-02",
)


def test_valid_query():
    validate(Q)


@pytest.mark.parametrize(
    "overrides",
    [
        {"client": "x"},
        {"server": "' OR 1=1"},
        {"before": "2026-1"},
        {"after": "2026-14"},
        {"after": "2026-01"},
        {"before": "2027-03"},
        {"cutoff": 0},
        {"cutoff": 0.5},
    ],
)
def test_invalid_filters(overrides):
    with pytest.raises(ValueError):
        validate(replace(Q, **overrides))
