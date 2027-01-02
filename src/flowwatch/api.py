"""API local de leitura. A aplicação só abre o DuckDB durante a consulta."""

import os
from pathlib import Path
from typing import Annotated

import duckdb
from fastapi import Depends, FastAPI, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from .collection import coverage
from .contracts import DEFAULT_DB, MissingCoverage
from .contracts import Query as Investigation
from .service import catalog, health, investigate


class Filters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client: str
    server: str
    before: str
    after: str
    cutoff: int = Field(default=500, gt=0)


class CoverageFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dataset: list[str] | None = None
    start: str | None = None
    end: str | None = None


class CatalogFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client: str | None = None
    server: str | None = None
    start: str | None = None
    end: str | None = None
    flow: str | None = None
    base: str | None = None
    endpoint: str | None = None


def create_app(db: Path | None = None) -> FastAPI:
    path = db if db is not None else Path(os.environ.get("FLOWWATCH_DB", DEFAULT_DB))
    app = FastAPI(title="FlowWatch", version="1.0", redoc_url=None)
    unavailable = "Base indisponível ou inválida. Confira a carga com flowwatch verify."

    @app.get("/health")
    def check_health() -> dict:
        try:
            return health(path)
        except (OSError, duckdb.Error, ValueError) as exc:
            raise HTTPException(503, unavailable) from exc

    @app.get("/coverage")
    def collection_status(filters: Annotated[CoverageFilters, Query()]) -> dict:
        try:
            return coverage(path, **filters.model_dump())
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except (OSError, duckdb.Error) as exc:
            raise HTTPException(503, unavailable) from exc

    @app.get("/catalog/{resource}")
    def browse(resource: str, filters: Annotated[CatalogFilters, Query()]) -> dict:
        try:
            return catalog(path, resource, filters.model_dump(exclude_none=True))
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except (OSError, duckdb.Error) as exc:
            raise HTTPException(503, unavailable) from exc

    def read(filters: Annotated[Filters, Query()]) -> dict:
        try:
            return investigate(path, Investigation(**filters.model_dump()))
        except MissingCoverage as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except (OSError, duckdb.Error) as exc:
            raise HTTPException(503, unavailable) from exc

    @app.get("/investigation")
    def investigation(result: Annotated[dict, Depends(read)]) -> dict:
        return result

    @app.get("/comparisons")
    def comparisons(result: Annotated[dict, Depends(read)]) -> dict:
        return result["comparisons"]

    @app.get("/ranking")
    def ranking(result: Annotated[dict, Depends(read)]) -> dict:
        return result["ranking"]

    return app
