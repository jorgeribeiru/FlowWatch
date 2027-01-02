"""HTTP simulado em memória, sem acesso ao portal."""

import io
from email.message import Message
from urllib.error import HTTPError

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
