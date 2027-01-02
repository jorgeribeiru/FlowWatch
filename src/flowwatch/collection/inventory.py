"""Estado da coleta, bloqueio por banco e reconciliação com o catálogo publicado."""

import json
import os
import time
from contextlib import contextmanager
from pathlib import Path

import duckdb

from ..full import has_payment_data, verify_artifacts
from ..storage import KINDS, sources
from ..storage.profiles import profile

DATASETS = {kind: name for name, kind in KINDS.items()}


def _store(db):
    return Path(str(db.resolve()) + ".files")


@contextmanager
def _lock(folder):
    """O sistema libera o bloqueio também quando o coletor termina abruptamente."""
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "sync.lock").open("a+b") as file:
        file.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError("Já existe uma sincronização em andamento para este banco.") from exc
        yield


def _save(path, state):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    # Leitores externos no Windows podem bloquear uma troca atômica por instantes.
    for delay in (0.05, 0.15, 0.3):
        try:
            tmp.replace(path)
            return
        except PermissionError:
            time.sleep(delay)
    tmp.replace(path)


def _load(db, *, published=None):
    path = _store(db) / "coleta" / "estado.json"
    state = (
        json.loads(path.read_text(encoding="utf-8")) if path.exists() else dict(rows={}, issues=[])
    )
    # Estados anteriores à R04 guardavam a data somente na fotografia da fonte ativa.
    # Aproveitar a data documentada sem assumir que a edição continua publicada.
    for row in state["rows"].values():
        cached = row.pop("active", None)
        if cached and cached.get("collected"):
            for edition in [*row.get("editions", {}).values(), row.get("original")]:
                if edition and edition["sha256"] == cached["sha256"]:
                    edition.setdefault("collected", cached["collected"])
    if db.is_file():
        with duckdb.connect(db, read_only=True) as con:
            current = profile(con)
            if current is None:
                # O rollback da primeira carga pode deixar um DuckDB sem tabelas.
                return state
            if current != "integral":
                raise ValueError("A coleta exige banco integral.")
            if published is not None:
                verify_artifacts(con, db)
                for kind, month, version, digest, origin, collected in con.sql("""
                    SELECT kind, mes, versao, sha256, origem, coletado_em
                    FROM revisoes_integrais
                """).fetchall():
                    key = f"{month}_{DATASETS[kind]}"
                    published.setdefault(key, {})[version] = dict(
                        sha256=digest, origin=origin, collected=collected
                    )
            payments = {}
            if con.sql(
                "SELECT 1 FROM information_schema.tables WHERE table_name='indicadores_revisao'"
            ).fetchone():
                payments = dict(
                    con.sql("""
                        SELECT sha256, pagamento FROM indicadores_revisao
                        JOIN fontes_ativas USING (kind, mes, versao, sha256)
                    """).fetchall()
                )
            for s in sources(con):
                dataset = DATASETS[s["kind"]]
                key = f"{s['mes']}_{dataset}"
                row = state["rows"].setdefault(
                    key,
                    dict(
                        dataset=dataset, month=s["mes"], themes=[], status="validated", reason=None
                    ),
                )
                payment = payments.get(s["sha256"])
                if payment is None:
                    payment = has_payment_data(con, s["kind"], _store(db) / s["parquet"])
                row["active"] = dict(
                    payment=payment,
                    version=s["versao"],
                    dados_ate=s["dados_ate"],
                    sha256=s["sha256"],
                    size=s["bytes"],
                    origin=s["origem"],
                    path=s["bronze"],
                    collected=s["coletado_em"],
                )
    return state
