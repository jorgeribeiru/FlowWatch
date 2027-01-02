"""HTTP simulado em memória, sem acesso ao portal."""

import io
from email.message import Message
from http.client import HTTPResponse
from urllib.error import HTTPError
from urllib.request import Request

import pytest

from flowwatch import transfer
from flowwatch.transfer import Http

URL = "https://dados.openfinancebrasil.org.br/arquivos/edicao.zip"


class Response(io.BytesIO):
    def __init__(self, body, status=200, **headers):
        super().__init__(body)
        self.status = status
        self.headers = Message()
        for key, value in headers.items():
            self.headers[key.replace("_", "-")] = str(value)


def simulated(*events):
    requests, delays = [], []
    replies = iter(events)

    def opener(request, timeout):
        assert timeout == 30
        requests.append(request)
        reply = next(replies)
        if isinstance(reply, int):
            raise HTTPError(URL, reply, "falha simulada", Message(), None)
        if isinstance(reply, Exception):
            raise reply
        return reply

    return Http(opener=opener, sleep=delays.append), requests, delays


@pytest.mark.parametrize(
    "url",
    [
        "http://dados.openfinancebrasil.org.br/x",
        "https://dados.openfinancebrasil.org.br:8080/x",
        "https://dados.openfinancebrasil.org.br.exemplo.com/x",
        "https://dados.openfinancebrasil.org.br@exemplo.com/x",
        "https://exemplo.com/x",
        "https://dados.openfinancebrasil.org.br/\n",
    ],
)
def test_reject_unofficial_links_and_redirects(url):
    http, requests, _ = simulated()
    with pytest.raises(ValueError, match="HTTPS"):
        http.page(url)
    assert not requests
    with pytest.raises(ValueError, match="HTTPS"):
        transfer._PortalRedirect().redirect_request(Request(URL), None, 302, "", {}, url)


def test_page_retry_and_head():
    http, requests, delays = simulated(
        503,
        TimeoutError(),
        Response("edição".encode()),
        Response(b"", Content_Length=12, ETag='"v3"', Last_Modified="ontem"),
    )
    assert http.page(URL) == "edição"
    assert delays == [1, 2]
    assert http.probe(URL) == dict(size=12, etag='"v3"', modified="ontem")
    assert requests[-1].get_method() == "HEAD"


def test_missing_file_preserves_prior_content(tmp_path):
    part = tmp_path / "edicao.part"
    part.write_bytes(b"anterior")
    http, requests, delays = simulated(404)
    with pytest.raises(OSError, match="HTTP 404"):
        http.download(URL, part)
    assert part.read_bytes() == b"anterior"
    assert len(requests) == 1 and not delays


def test_revalidation_requires_strong_etag(tmp_path):
    part = tmp_path / "edicao.part"
    http, requests, _ = simulated(304, Response(b"abc"))
    assert http.download(URL, part, etag='"v2"')["unchanged"]
    assert requests[0].get_header("If-none-match") == '"v2"'
    assert not part.exists()
    assert http.download(URL, part, etag='W/"v2"')["size"] == 3
    assert not requests[1].has_header("If-none-match")


@pytest.mark.parametrize("chunk", [2, 1024])
def test_count_partial_http_body_once_on_retry(tmp_path, monkeypatch, chunk):
    class Socket:
        def makefile(self, mode):
            return io.BytesIO(b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n3\r\nabc\r\n")

    monkeypatch.setattr(transfer, "CHUNK", chunk)
    broken = HTTPResponse(Socket())
    broken.begin()
    http, requests, delays = simulated(broken, Response(b"abcdef", Content_Length=6))
    part = tmp_path / "edicao.part"
    assert http.download(URL, part)["size"] == 6
    assert len(requests) == 2 and delays == [1]
    assert http.received_bytes == 9 and part.read_bytes() == b"abcdef"


def test_interruption_resumes_in_another_run(tmp_path):
    part = tmp_path / "edicao.part"
    http, _, delays = simulated(
        Response(b"abc", Content_Length=6, ETag='"v3"'), 503, ConnectionResetError()
    )
    with pytest.raises(OSError, match="transferência"):
        http.download(URL, part)
    assert delays == [1, 2]
    assert part.read_bytes() == b"abc"
    http, requests, _ = simulated(
        Response(b"def", 206, Content_Range="bytes 3-5/6", ETag='"v3"', Content_Length=3)
    )
    assert http.download(URL, part) == dict(size=6, etag='"v3"', modified=None, unchanged=False)
    assert http.received_bytes == 3
    assert requests[0].get_header("Range") == "bytes=3-"
    assert requests[0].get_header("If-range") == '"v3"'
    assert part.read_bytes() == b"abcdef"
    assert not part.with_name(part.name + ".json").exists()


@pytest.mark.parametrize("strong", [True, False])
def test_restart_for_new_edition_or_no_validator(tmp_path, strong):
    part = tmp_path / "edicao.part"
    http, requests, _ = simulated(
        Response(b"abc", Content_Length=6, ETag='"v3"' if strong else 'W/"v3"'),
        Response(b"novo", ETag='"v4"'),
    )
    assert http.download(URL, part)["etag"] == '"v4"'
    assert requests[1].has_header("Range") is strong
    assert part.read_bytes() == b"novo"


def test_restart_on_range_unavailable(tmp_path):
    part = tmp_path / "edicao.part"
    http, requests, _ = simulated(
        Response(b"abc", Content_Length=6, ETag='"v3"'), 416, Response(b"novo")
    )
    http.download(URL, part)
    assert not requests[2].has_header("Range")
    assert part.read_bytes() == b"novo"


def test_new_etag_in_partial_response_forces_full_request(tmp_path):
    part = tmp_path / "edicao.part"
    http, requests, _ = simulated(
        Response(b"abc", Content_Length=6, ETag='"v3"'),
        Response(b"def", 206, Content_Range="bytes 3-5/6", ETag='"v4"'),
        Response(b"novo", ETag='"v4"'),
    )
    assert http.download(URL, part)["etag"] == '"v4"'
    assert not requests[2].has_header("Range")
    assert part.read_bytes() == b"novo"


@pytest.mark.parametrize(
    "headers,body",
    [
        ({}, b"XYZ"),
        ({"Content_Range": "bytes 2-5/6"}, b"XYZ"),
        ({"Content_Range": "bytes 3-5/9"}, b"XYZ"),
        ({"Content_Range": "bytes 3-6/7"}, b"WXYZ"),
        ({"Content_Range": "bytes 3-5/6", "Content_Length": "x"}, b"XYZ"),
        ({"Content_Range": "bytes 3-5/6", "Content_Length": 2}, b"XYZ"),
        ({"Content_Range": "bytes 3-5/6"}, b"XY"),
        ({"Content_Range": "bytes 3-5/6"}, b"WXYZ"),
    ],
)
def test_never_append_unverified_range(tmp_path, headers, body, monkeypatch):
    monkeypatch.setattr(transfer, "CHUNK", 2)
    part = tmp_path / "edicao.part"
    http, requests, _ = simulated(
        Response(b"abc", Content_Length=6, ETag='"v3"'),
        Response(body, 206, ETag='"v3"', **headers),
        Response(b"abcdef", Content_Length=6),
    )
    with pytest.raises(ValueError):
        http.download(URL, part)
    assert part.read_bytes() == b"abc"
    assert not part.with_suffix(".part.json").exists()
    assert http.download(URL, part)["size"] == 6
    assert [r.get_header("Range") for r in requests] == [None, "bytes=3-", None]
    assert part.read_bytes() == b"abcdef"


def test_stream_limits_and_missing_length(tmp_path, monkeypatch):
    monkeypatch.setattr(transfer, "PAGE_LIMIT", 3)
    monkeypatch.setattr(transfer, "DOWNLOAD_LIMIT", 4)
    monkeypatch.setattr(transfer, "CHUNK", 2)
    http, _, _ = simulated(Response(b"1234"), Response(b""), Response(b"abcde"))
    with pytest.raises(ValueError, match="limite"):
        http.page(URL)
    assert http.probe(URL) == dict(size=None, etag=None, modified=None)
    part = tmp_path / "edicao.part"
    with pytest.raises(ValueError, match="tamanho"):
        http.download(URL, part)
    assert part.read_bytes() == b"abcd"
