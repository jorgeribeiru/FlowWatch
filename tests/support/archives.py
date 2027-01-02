"""Construtores de ZIPs e manifestos para fontes interpretadas e preservadas."""

import hashlib
from io import BytesIO
from zipfile import ZipFile

CALLS = "chamadas-entre-instituicoes"
FUNNEL = "funil-de-conversao"
HEADER = {
    CALLS: "data,base,cliente_id,cliente,servidor_id,servidor,endpoint,desfecho,classe_de_erro,chamadas",
    FUNNEL: "mes,fluxo,cliente_id,cliente,servidor_id,servidor,ordem_da_etapa,etapa,nome_da_etapa,papel,base,requisicoes",
}
CALL = "2026-10-31,pcm_reports_payments,001,,002,,/rota,success,,0"
PAYMENT = "2026-10,pagamento,001,,002,,4,04a,Início,CLIENT,PAYMENTS,0"
FINISH = "2026-10,pagamento,001,,002,,12,10,Fim,SERVER,PAYMENTS,0"


def package(
    root,
    rows,
    *,
    version=1,
    kind=CALLS,
    count=None,
    header=None,
    extra=False,
    wrong_type=False,
    summary="",
):
    folder = root / "originais"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"2026-10_{kind}.zip"
    count = count or len(rows)
    data = "#\n" * 4 + (header or HEADER[kind]) + "\n" + "\n".join(rows) + "\n"
    types = dict(data="data", ordem_da_etapa="inteiro", chamadas="inteiro", requisicoes="inteiro")
    if wrong_type:
        types["data"] = "texto"
    fields = "\n".join(f"{c}  {types.get(c, 'texto')}  descrição" for c in HEADER[kind].split(","))
    dictionary = (
        summary
        + f"""Mês de referência 2026-10
Dados até 2026-10-31
Versão do arquivo {version}
Arquivo gerado em 2026-11-03T13:00:00Z
Apuração do mês 2026-11-02T00:00:00Z
{path.stem}.csv {len(data.encode())} bytes
{fields}
Linhas {count}
"""
    )
    with ZipFile(path, "w") as archive:
        archive.writestr("LEIA-ME.txt", dictionary)
        archive.writestr(path.stem + ".csv", data)
        archive.writestr(path.stem + ".jsonl", "representação alternativa ignorada")
        if extra:
            archive.writestr("../fora", "fora")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return (
        f"originais/{path.name};{version};{count};2026-11-03T13:00:00Z;{digest};"
        f"https://dados.openfinancebrasil.org.br/arquivos/{path.name}"
    )


def manifest(root, *entries):
    (root / "manifesto.csv").write_text(
        "arquivo;versao;linhas;data_geracao_utc;sha256_do_zip;origem\n" + "\n".join(entries),
        encoding="utf-8",
    )


def synthetic(version, month="2026-10", day=31, methods=()):
    stream = BytesIO()
    with ZipFile(stream, "w") as z:
        z.writestr(
            "LEIA-ME.txt",
            f"Mês de referência: {month} (31 dias)\nVersão do arquivo: {version}\n"
            f"Dados até: {month}-{day}\nArquivo gerado em 2026-11-03T12:00:00Z\n"
            "Apuração do mês 2026-11-02T00:00:00Z\n",
        )
        z.writestr("exemplo.txt", "\n".join(f"{method} /rota" for method in methods))
    return stream.getvalue(), None
