"""Transporte HTTPS do catálogo. A publicação dos originais cabe ao sincronizador."""

import json
import re
import time
from http.client import HTTPException, IncompleteRead
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

HOST = "dados.openfinancebrasil.org.br"
PAGE_LIMIT = 8 * 1024**2
DOWNLOAD_LIMIT = 8 * 1024**3
CHUNK = 1024**2


def validate_url(url: str) -> str:
    parts = urlsplit(url)
    if (
        parts.scheme != "https"
        or parts.netloc.lower() not in (HOST, HOST + ":443")
        or not url.isascii()
        or re.search(r"[\x00-\x20\x7f\\]", url)
    ):
        raise ValueError("URL fora do portal HTTPS oficial")
    return url


class _PortalRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_url(newurl)
        target = super().redirect_request(req, fp, code, msg, headers, newurl)
        target.method = req.get_method()  # HEAD deve permanecer uma sondagem sem corpo.
        return target


def _strong(etag):
    return isinstance(etag, str) and re.fullmatch(r'"[!#-~]*"', etag) is not None


def _metadata(headers):
    size = headers.get("Content-Length")
    if size is not None and not re.fullmatch(r"[0-9]+", size):
        raise ValueError("Content-Length inválido")
    return dict(
        size=int(size) if size is not None else None,
        etag=headers.get("ETag"),
        modified=headers.get("Last-Modified"),
    )


def _resume(path, part, url):
    if part.is_file() and path.is_file():
        try:
            info = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            return None
        if isinstance(info, dict) and info.get("url") == url and _strong(info.get("etag")):
            return info
    return None


def _write(response, path, part, url, offset, previous, chunks):
    meta = _metadata(response.headers)
    total = meta["size"]
    if response.status == 206:
        returned = response.headers.get("Content-Range", "")
        match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", returned)
        if not offset or not match:
            raise ValueError("Resposta parcial sem confirmação de faixa e edição")
        if meta["etag"] != previous["etag"]:
            path.unlink(missing_ok=True)
            raise ConnectionError("Edição da faixa não confirmada, reiniciar download")
        start, end, total = map(int, match.groups())
        valid_length = meta["size"] in (None, total - offset)
        if (
            start != offset
            or end != total - 1
            or start > end
            or not valid_length
            or previous.get("total") not in (None, total)
        ):
            raise ValueError("Content-Range divergente")
    elif response.status == 200:
        # O servidor pode ter ignorado Range ou substituído a edição desde a interrupção.
        offset = 0
    else:
        raise ValueError(f"HTTP {response.status} inesperado no download")
    if total is not None and total > DOWNLOAD_LIMIT:
        raise ValueError("Download acima do limite")
    with part.open("ab" if offset else "wb") as stream:
        if not offset:
            path.write_text(
                json.dumps(dict(url=url, etag=meta["etag"], total=total)), encoding="utf-8"
            )
        size = offset
        for chunk in chunks:
            size += len(chunk)
            if size > DOWNLOAD_LIMIT or (total is not None and size > total):
                raise ValueError("Download excedeu o tamanho permitido")
            stream.write(chunk)
    if total is not None and size != total:
        if offset:
            raise ValueError("Comprimento da resposta parcial divergente")
        raise ConnectionError(f"Download interrompido após {size} de {total} bytes")
    if not size:
        raise ValueError("Download vazio")
    path.unlink(missing_ok=True)
    return {**meta, "size": size, "unchanged": False}


class Http:
    """No máximo três tentativas sequenciais, com espera e timeout por operação."""

    def __init__(self, *, opener=None, sleep=time.sleep):
        self._open = opener or build_opener(_PortalRedirect()).open
        self._sleep = sleep
        self.received_bytes = 0

    def _chunks(self, response):
        while True:
            try:
                chunk = response.read(CHUNK)
            except IncompleteRead as exc:
                # O corpo parcial chegou pela rede, mas não integra o prefixo gravado.
                self.received_bytes += len(exc.partial)
                raise
            if not chunk:
                return
            self.received_bytes += len(chunk)
            yield chunk

    def _retry(self, operation):
        for attempt in range(3):
            try:
                return operation()
            except HTTPError as exc:
                exc.close()
                if exc.code not in (408, 429, 500, 502, 503, 504) or attempt == 2:
                    raise OSError(f"HTTP {exc.code} no portal") from exc
            except (URLError, ConnectionError, TimeoutError, HTTPException) as exc:
                if attempt == 2:
                    raise OSError(f"Falha na transferência: {exc}") from exc
            self._sleep(2**attempt)

    def _fetch(self, url, head=False):
        request = Request(validate_url(url), method="HEAD" if head else "GET")
        with self._open(request, timeout=30) as response:
            if response.status != 200:
                raise ValueError(f"HTTP {response.status} inesperado no catálogo")
            if head:
                return _metadata(response.headers)
            data = response.read(PAGE_LIMIT + 1)
            if len(data) > PAGE_LIMIT:
                raise ValueError("Página do catálogo acima do limite")
            size = _metadata(response.headers)["size"]
            if size is not None and size != len(data):
                raise ConnectionError("Página do catálogo incompleta")
            return data.decode("utf-8-sig")

    def page(self, url: str) -> str:
        return self._retry(lambda: self._fetch(url))

    def probe(self, url: str) -> dict:
        return self._retry(lambda: self._fetch(url, head=True))

    def download(self, url: str, part: Path, *, etag: str | None = None) -> dict:
        """Retomar somente com a mesma URL e um ETag forte para o prefixo em disco."""
        validate_url(url)
        path = part.with_name(part.name + ".json")
        part.parent.mkdir(parents=True, exist_ok=True)

        def attempt():
            previous = _resume(path, part, url)
            offset = part.stat().st_size if previous else 0
            request = Request(url)
            if offset:
                request.add_header("Range", f"bytes={offset}-")
                request.add_header("If-Range", previous["etag"])
            elif _strong(etag):
                request.add_header("If-None-Match", etag)
            try:
                with self._open(request, timeout=30) as response:
                    try:
                        return _write(
                            response, path, part, url, offset, previous, self._chunks(response)
                        )
                    except ValueError:
                        if response.status == 206:
                            # Um 206 inconsistente não pode perpetuar o mesmo Range.
                            path.unlink(missing_ok=True)
                            if offset:
                                with part.open("r+b") as stream:
                                    stream.truncate(offset)
                        raise
            except HTTPError as exc:
                if exc.code == 304 and not offset and _strong(etag):
                    exc.close()
                    return dict(
                        size=None,
                        etag=etag,
                        modified=exc.headers.get("Last-Modified"),
                        unchanged=True,
                    )
                if exc.code == 416 and offset:
                    exc.close()
                    path.unlink(missing_ok=True)
                    raise ConnectionError("Faixa indisponível, reiniciar download") from exc
                raise

        return self._retry(attempt)
