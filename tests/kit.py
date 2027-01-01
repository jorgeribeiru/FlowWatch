"""Kits artificiais mínimos exercitam falhas sem tocar no material externo."""

import hashlib
from pathlib import Path

MANIFEST = "fontes/manifesto_originais.csv"
FUNNEL = "2026-10_funil-de-conversao.csv"
CALLS = "2026-10_chamadas-entre-instituicoes_recorte_btg_nu.csv"


def checksums(root):
    files = [root / MANIFEST, *sorted((root / "entrada").glob("*.csv"))]
    (root / "SHA256SUMS.txt").write_text(
        "".join(
            f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(root).as_posix()}\n"
            for p in files
        ),
        encoding="utf-8",
    )


def make_kit(root: Path) -> Path:
    data = root / "entrada"
    data.mkdir()
    (root / "fontes").mkdir()
    manifest = ["arquivo;versao;linhas"]
    for month in ("2026-10", "2026-11"):
        funnel = f"{month}_funil-de-conversao"
        calls = f"{month}_chamadas-entre-instituicoes"
        manifest.extend([f"originais/{funnel}.zip;1;6", f"originais/{calls}.zip;1;1000"])
        steps = [("01", 4), ("04a", 4), ("05", 2), ("06", 4), ("09a", 1), ("10", 3)]
        (data / f"{funnel}.csv").write_text(
            "# teste\n"
            * 4
            + "mes,fluxo,cliente_id,cliente,servidor_id,servidor,ordem_da_etapa,etapa,"
            "nome_da_etapa,papel,base,requisicoes\n"
            + "".join(
                f"{month},pagamento,a,,b,B,{i},{code},Etapa,CLIENT,PAYMENTS,{value}\n"
                for i, (code, value) in enumerate(steps, 1)
            ),
            encoding="utf-8",
        )
        (data / f"{calls}_recorte_btg_nu.csv").write_text(
            "# teste\n" * 4 + "data,base,cliente_id,cliente,servidor_id,servidor,endpoint,desfecho,"
            "classe_de_erro,chamadas\n"
            + f"{month}-01,pcm_reports_payments,a,A,b,B,/payments/v5/consents,success,,1\n"
            * 2,
            encoding="utf-8",
        )
    (root / MANIFEST).write_text("\n".join(manifest) + "\n", encoding="utf-8")
    checksums(root)
    return data


def replace(path, old, new):
    content = path.read_text(encoding="utf-8")
    assert old in content
    path.write_text(content.replace(old, new), encoding="utf-8")
