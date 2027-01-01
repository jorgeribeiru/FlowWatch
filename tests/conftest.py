"""Um par fictício mínimo para as interfaces locais."""

import pytest
from kit import checksums, make_kit, replace

from flowwatch.contracts import Query
from flowwatch.ingest import load


@pytest.fixture
def local_case(tmp_path):
    data = make_kit(tmp_path)
    client, server = [f"00000000-0000-4000-8000-{i:012d}" for i in (1, 2)]
    for path in data.glob("*.csv"):
        replace(path, ",a,", f",{client},")
        replace(path, ",b,", f",{server},")
    checksums(tmp_path)
    db = tmp_path / "test.duckdb"
    load(data, db)
    return db, Query(client, server, "2026-10", "2026-11", 1)
