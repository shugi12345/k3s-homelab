"""Artifactory REST API mock.

A minimal in-memory FastAPI implementation of the JFrog Artifactory REST API
surface used by CI pipelines: ping, repository management, artifact upload /
download, storage info and search. Artifact bytes are held in a process-memory
dict keyed by "repo/path" and reset on restart.

Swagger UI is served at /docs.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel

app = FastAPI(
    title="Artifactory Mock",
    description="In-memory mock of the JFrog Artifactory REST API.",
    version="1.0.0",
)

# --------------------------------------------------------------------------- #
# In-memory state
# --------------------------------------------------------------------------- #
# repo key -> repo config
REPOS: dict[str, dict[str, Any]] = {
    "example-repo-local": {
        "key": "example-repo-local",
        "type": "LOCAL",
        "packageType": "generic",
        "rclass": "local",
    }
}
# "repo/path" -> {"data": bytes, "created": str, "sha256": str}
FILES: dict[str, dict[str, Any]] = {}


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


class RepoConfig(BaseModel):
    rclass: str = "local"
    packageType: str = "generic"


# --------------------------------------------------------------------------- #
# System
# --------------------------------------------------------------------------- #
@app.get("/artifactory/api/system/ping")
def ping() -> Response:
    return Response(content="OK", media_type="text/plain")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


# --------------------------------------------------------------------------- #
# Repositories
# --------------------------------------------------------------------------- #
@app.get("/artifactory/api/repositories")
def list_repositories() -> list[dict[str, Any]]:
    return [
        {"key": r["key"], "type": r["type"], "packageType": r["packageType"],
         "url": f"/artifactory/{r['key']}"}
        for r in REPOS.values()
    ]


@app.put("/artifactory/api/repositories/{key}")
def create_repository(key: str, body: RepoConfig) -> dict[str, str]:
    REPOS[key] = {
        "key": key,
        "type": body.rclass.upper(),
        "packageType": body.packageType,
        "rclass": body.rclass,
    }
    return {"message": f"Repository {key} created successfully."}


# --------------------------------------------------------------------------- #
# Storage info & search (declared before the catch-all artifact routes)
# --------------------------------------------------------------------------- #
@app.get("/artifactory/api/storage/{repo}/{path:path}")
def storage_info(repo: str, path: str) -> dict[str, Any]:
    full = f"{repo}/{path}"
    entry = FILES.get(full)
    if entry is None:
        raise HTTPException(status_code=404, detail="Unable to find item")
    return {
        "repo": repo,
        "path": f"/{path}",
        "created": entry["created"],
        "lastModified": entry["created"],
        "downloadUri": f"/artifactory/{full}",
        "size": str(len(entry["data"])),
        "checksums": {"sha256": entry["sha256"]},
    }


@app.post("/artifactory/api/search/artifact")
def search_artifact(name: str = "", repos: str = "") -> dict[str, Any]:
    results = []
    for full, entry in FILES.items():
        if name and name not in full:
            continue
        repo, _, path = full.partition("/")
        if repos and repo not in repos.split(","):
            continue
        results.append({"uri": f"/artifactory/api/storage/{full}"})
    return {"results": results}


# --------------------------------------------------------------------------- #
# Artifact upload / download (catch-all path — declared last)
# --------------------------------------------------------------------------- #
@app.put("/artifactory/{repo}/{path:path}", status_code=201)
async def upload_artifact(repo: str, path: str, request: Request) -> dict[str, Any]:
    if repo not in REPOS:
        # Auto-create the repo so naive `curl -T` uploads succeed, as real
        # Artifactory does when the repo already exists.
        raise HTTPException(status_code=404, detail=f"Repository {repo} not found")
    data = await request.body()
    sha256 = hashlib.sha256(data).hexdigest()
    full = f"{repo}/{path}"
    FILES[full] = {"data": data, "created": _now(), "sha256": sha256}
    return {
        "repo": repo,
        "path": f"/{path}",
        "downloadUri": f"/artifactory/{full}",
        "size": str(len(data)),
        "checksums": {"sha256": sha256},
    }


@app.get("/artifactory/{repo}/{path:path}")
def download_artifact(repo: str, path: str) -> Response:
    full = f"{repo}/{path}"
    entry = FILES.get(full)
    if entry is None:
        raise HTTPException(status_code=404, detail="Unable to find item")
    return Response(content=entry["data"], media_type="application/octet-stream")
