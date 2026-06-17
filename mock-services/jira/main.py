"""Jira REST API v2 mock.

A tiny in-memory FastAPI app implementing the slice of the Jira Cloud/Server
REST v2 API that CI tooling (Jenkins, ArgoCD notifications, scripts) typically
touches. State lives in process memory and resets on restart — this is a mock,
not a database.

Swagger UI is served at /docs.
"""
from __future__ import annotations

import copy
import re
from datetime import datetime, timezone
from itertools import count
from typing import Any

from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel, Field

app = FastAPI(
    title="Jira Mock",
    description="In-memory mock of the Jira REST API v2.",
    version="1.0.0",
)

# --------------------------------------------------------------------------- #
# In-memory state
# --------------------------------------------------------------------------- #
PROJECTS: dict[str, dict[str, Any]] = {}
ISSUES: dict[str, dict[str, Any]] = {}
COMMENTS: dict[str, list[dict[str, Any]]] = {}
_issue_counter = count(1)
_comment_counter = count(1)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000%z")


# Seed a default project so callers have something to attach issues to.
PROJECTS["DEMO"] = {
    "id": "10000",
    "key": "DEMO",
    "name": "Demo Project",
    "projectTypeKey": "software",
}


# --------------------------------------------------------------------------- #
# Request models
# --------------------------------------------------------------------------- #
class ProjectCreate(BaseModel):
    key: str
    name: str
    projectTypeKey: str = "software"


class IssueFields(BaseModel):
    summary: str = ""
    description: str | Any = ""
    project: dict[str, Any] = Field(default_factory=dict)
    issuetype: dict[str, Any] = Field(default_factory=dict)
    priority: dict[str, Any] = Field(default_factory=dict)
    labels: list[str] = Field(default_factory=list)


class IssueCreate(BaseModel):
    fields: IssueFields


class IssueUpdate(BaseModel):
    fields: dict[str, Any] = Field(default_factory=dict)


class Transition(BaseModel):
    transition: dict[str, Any]


class CommentCreate(BaseModel):
    body: str


# --------------------------------------------------------------------------- #
# Static reference data
# --------------------------------------------------------------------------- #
ISSUE_TYPES = [
    {"id": "1", "name": "Bug", "subtask": False},
    {"id": "2", "name": "Task", "subtask": False},
    {"id": "3", "name": "Story", "subtask": False},
    {"id": "4", "name": "Epic", "subtask": False},
    {"id": "5", "name": "Sub-task", "subtask": True},
]

PRIORITIES = [
    {"id": "1", "name": "Highest"},
    {"id": "2", "name": "High"},
    {"id": "3", "name": "Medium"},
    {"id": "4", "name": "Low"},
    {"id": "5", "name": "Lowest"},
]

STATUSES = [
    {"id": "1", "name": "To Do", "statusCategory": {"key": "new", "name": "To Do"}},
    {"id": "2", "name": "In Progress",
     "statusCategory": {"key": "indeterminate", "name": "In Progress"}},
    {"id": "3", "name": "Done", "statusCategory": {"key": "done", "name": "Done"}},
]

TRANSITIONS = [
    {"id": "11", "name": "To Do",                "to": {"name": "To Do"}},
    {"id": "21", "name": "In Progress",           "to": {"name": "In Progress"}},
    {"id": "31", "name": "Done",                  "to": {"name": "Done"}},
    {"id": "41", "name": "Triaged",               "to": {"name": "Triaged"}},
    {"id": "51", "name": "Waiting for Customer",  "to": {"name": "Waiting for Customer"}},
    {"id": "61", "name": "Closed",               "to": {"name": "Closed"}},
]


# --------------------------------------------------------------------------- #
# Auth / identity
# --------------------------------------------------------------------------- #
@app.get("/rest/api/2/myself")
def myself() -> dict[str, Any]:
    return {
        "accountId": "mock-account-id",
        "name": "mockuser",
        "displayName": "Mock User",
        "emailAddress": "mockuser@devops.local",
        "active": True,
    }


# --------------------------------------------------------------------------- #
# Projects
# --------------------------------------------------------------------------- #
@app.get("/rest/api/2/project")
def list_projects() -> list[dict[str, Any]]:
    return list(PROJECTS.values())


@app.post("/rest/api/2/project", status_code=201)
def create_project(body: ProjectCreate) -> dict[str, Any]:
    key = body.key.upper()
    if key in PROJECTS:
        raise HTTPException(status_code=400, detail="Project key already exists")
    project = {
        "id": str(10000 + len(PROJECTS)),
        "key": key,
        "name": body.name,
        "projectTypeKey": body.projectTypeKey,
    }
    PROJECTS[key] = project
    return project


# --------------------------------------------------------------------------- #
# Issues
# --------------------------------------------------------------------------- #
def _project_key_from_fields(fields: IssueFields) -> str:
    proj = fields.project or {}
    key = proj.get("key")
    if not key and proj.get("id"):
        for p in PROJECTS.values():
            if p["id"] == proj["id"]:
                key = p["key"]
                break
    return (key or "DEMO").upper()


@app.post("/rest/api/2/issue", status_code=201)
def create_issue(body: IssueCreate) -> dict[str, Any]:
    project_key = _project_key_from_fields(body.fields)
    if project_key not in PROJECTS:
        raise HTTPException(status_code=400, detail=f"Unknown project {project_key}")

    num = next(_issue_counter)
    key = f"{project_key}-{num}"
    issue_id = str(10000 + num)
    issuetype = body.fields.issuetype or {"name": "Task"}
    priority = body.fields.priority or {"name": "Medium"}

    issue = {
        "id": issue_id,
        "key": key,
        "self": f"/rest/api/2/issue/{key}",
        "fields": {
            "summary": body.fields.summary,
            "description": body.fields.description,
            "project": PROJECTS[project_key],
            "issuetype": issuetype,
            "priority": priority,
            "labels": body.fields.labels,
            "status": {"name": "To Do",
                       "statusCategory": {"key": "new", "name": "To Do"}},
            "created": _now(),
            "updated": _now(),
        },
    }
    ISSUES[key] = issue
    COMMENTS[key] = []
    return {"id": issue_id, "key": key, "self": issue["self"]}


@app.get("/rest/api/2/issue/{key}")
def get_issue(key: str) -> dict[str, Any]:
    issue = ISSUES.get(key.upper())
    if issue is None:
        raise HTTPException(status_code=404, detail="Issue does not exist")
    result = copy.deepcopy(issue)
    result["fields"]["comment"] = {"comments": COMMENTS.get(key.upper(), [])}
    return result


@app.put("/rest/api/2/issue/{key}")
def update_issue(key: str, body: IssueUpdate) -> Response:
    issue = ISSUES.get(key.upper())
    if issue is None:
        raise HTTPException(status_code=404, detail="Issue does not exist")
    issue["fields"].update(body.fields)
    issue["fields"]["updated"] = _now()
    return Response(status_code=204)


@app.post("/rest/api/2/issue/{key}/comment", status_code=201)
def add_comment(key: str, body: CommentCreate) -> dict[str, Any]:
    if key.upper() not in ISSUES:
        raise HTTPException(status_code=404, detail="Issue does not exist")
    comment: dict[str, Any] = {
        "id": str(next(_comment_counter)),
        "author": {"name": "mockuser", "displayName": "Mock User"},
        "body": body.body,
        "created": _now(),
    }
    COMMENTS.setdefault(key.upper(), []).append(comment)
    ISSUES[key.upper()]["fields"]["updated"] = _now()
    return comment


@app.get("/rest/api/2/issue/{key}/transitions")
def list_transitions(key: str) -> dict[str, Any]:
    if key.upper() not in ISSUES:
        raise HTTPException(status_code=404, detail="Issue does not exist")
    return {"transitions": TRANSITIONS}


@app.post("/rest/api/2/issue/{key}/transitions")
def transition_issue(key: str, body: Transition) -> Response:
    issue = ISSUES.get(key.upper())
    if issue is None:
        raise HTTPException(status_code=404, detail="Issue does not exist")
    transition_id = str(body.transition.get("id", ""))
    target = next((t for t in TRANSITIONS if t["id"] == transition_id), None)
    if target is None:
        raise HTTPException(status_code=400, detail="Invalid transition id")
    issue["fields"]["status"] = {"name": target["to"]["name"]}
    issue["fields"]["updated"] = _now()
    return Response(status_code=204)


# --------------------------------------------------------------------------- #
# Search — minimal JQL support (labels filter; everything else returns all)
# --------------------------------------------------------------------------- #
def _apply_jql(issues: list[dict[str, Any]], jql: str) -> list[dict[str, Any]]:
    # Handle: labels = "value"
    m = re.search(r'\blabels\s*=\s*"([^"]*)"', jql)
    if m:
        label = m.group(1)
        return [i for i in issues if label in i["fields"].get("labels", [])]
    return issues


@app.get("/rest/api/2/search")
def search(jql: str = "", maxResults: int = 50, startAt: int = 0) -> dict[str, Any]:
    issues = _apply_jql(list(ISSUES.values()), jql)
    window = issues[startAt:startAt + maxResults]
    return {
        "startAt": startAt,
        "maxResults": maxResults,
        "total": len(issues),
        "issues": window,
    }


# --------------------------------------------------------------------------- #
# Reference data
# --------------------------------------------------------------------------- #
@app.get("/rest/api/2/issuetype")
def issuetypes() -> list[dict[str, Any]]:
    return ISSUE_TYPES


@app.get("/rest/api/2/priority")
def priorities() -> list[dict[str, Any]]:
    return PRIORITIES


@app.get("/rest/api/2/status")
def statuses() -> list[dict[str, Any]]:
    return STATUSES


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
