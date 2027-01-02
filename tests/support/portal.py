"""Catálogo e downloads simulados com troca de edição e falha por conjunto."""

from .archives import CALL, CALLS, package


class Portal:
    def __init__(self, root):
        self.folder = root
        self.files = {}
        self.fail = set()
        self.requests = []
        self.revise(1)

    def revise(self, version, **kwargs):
        name = package(self.folder, [CALL] * version, version=version, **kwargs).split(";")[0]
        self.files[CALLS] = (self.folder / name).read_bytes(), f'"v{version}"'

    def page(self, url):
        return "".join(f'<a href="/arquivos/2026-10_{name}.zip">link</a>' for name in self.files)

    def _get(self, url):
        dataset = url.rsplit("_", 1)[1][:-4]
        if dataset in self.fail:
            raise OSError("HTTP 404 no portal")
        return self.files[dataset]

    def probe(self, url):
        data, etag = self._get(url)
        return dict(size=len(data), etag=etag, modified=None)

    def download(self, url, part, *, etag=None):
        self.requests.append((url, etag))
        data, current = self._get(url)
        same = bool(current and current == etag)
        if not same:
            part.write_bytes(data)
        return dict(size=len(data), etag=current, modified=None, unchanged=same)
