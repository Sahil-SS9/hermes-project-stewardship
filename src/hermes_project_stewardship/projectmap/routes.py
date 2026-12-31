"""The project map's routes. In their own module, like the daily check's, so ``api/server.py`` carries one call.

Reads need no permission, like every other GET: the map only reads a project's own folder on this computer. The one
write -- making a task from a change -- needs the same capability and the same signed-in person the daily check
needs, because a task can be handed to a bot.
"""
from __future__ import annotations

import re
from typing import Any, Callable, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .errors import MapError, NotThere
from .atlas import atlas as build_atlas, atlas_code
from .service import ProjectMap

WRITE_CAPABILITY = "project_archive"
_SHA = re.compile("^[0-9a-fA-F]{7,64}$")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MakeTaskRequest(_Strict):
    sha: Optional[str] = Field(default=None, max_length=64)
    path: Optional[str] = Field(default=None, min_length=1, max_length=1000)
    line: Optional[int] = Field(default=None, ge=1, le=1000000)
    part: Optional[str] = Field(default=None, min_length=1, max_length=60)
    title: Optional[str] = Field(default=None, min_length=1, max_length=140)


class RenamePartRequest(_Strict):
    part: str = Field(min_length=1, max_length=60)
    name: str = Field(min_length=1, max_length=80)


class FavouriteRequest(_Strict):
    drawing: str = Field(min_length=1, max_length=60)
    starred: bool = True


def install(router: APIRouter, project_map: ProjectMap, *, authority: Callable[[str], str]) -> None:
    """Register the routes. ``authority`` answers who asks, and refuses who may not change anything here."""

    def answered(call: Callable[[], Any]) -> Any:
        try:
            return call()
        except NotThere as exc:
            raise HTTPException(404, str(exc)) from None
        except MapError as exc:
            raise HTTPException(422, str(exc)) from None

    def may_write() -> bool:
        try:
            authority(WRITE_CAPABILITY)
        except HTTPException:
            return False
        return True

    @router.get("/project-map/projects")
    def map_projects():
        return {**project_map.projects(), "can_write": may_write()}

    @router.get("/project-map/projects/{pid}")
    def map_project(pid: str):
        return {**answered(lambda: project_map.simple(pid)), "can_write": may_write()}

    @router.get("/project-map/projects/{pid}/atlas")
    def map_atlas(pid: str):
        return answered(lambda: build_atlas(project_map, pid))

    @router.get("/project-map/projects/{pid}/atlas/code")
    def map_atlas_code(pid: str):
        return answered(lambda: atlas_code(project_map, pid))

    @router.get("/project-map/projects/{pid}/technical")
    def map_technical(pid: str):
        return {**answered(lambda: project_map.technical(pid)), "can_write": may_write()}

    @router.get("/project-map/projects/{pid}/part")
    def map_part(pid: str, name: str):
        return answered(lambda: project_map.part(pid, name))

    @router.get("/project-map/projects/{pid}/file")
    def map_file(pid: str, path: str):
        return answered(lambda: project_map.file(pid, path))

    @router.get("/project-map/projects/{pid}/change")
    def map_change(pid: str, sha: str):
        if not _SHA.match(sha or ""):
            raise HTTPException(422, "that doesn't look like a change to look up")
        return answered(lambda: project_map.change(pid, sha))

    @router.get("/project-map/projects/{pid}/line")
    def map_line(pid: str, path: str, line: int, sha: Optional[str] = None):
        if sha is not None and not _SHA.match(sha):
            raise HTTPException(422, "that doesn't look like a change to compare against")
        return answered(lambda: project_map.line(pid, path, line, sha=sha))

    @router.get("/project-map/projects/{pid}/task")
    def map_task(pid: str, task: str, change: Optional[str] = None):
        if change is not None and not _SHA.match(change):
            raise HTTPException(422, "that doesn't look like a change to look a task up by")
        return answered(lambda: project_map.task(pid, task_id=task, change=change))

    @router.post("/project-map/projects/{pid}/task")
    def map_make_task(pid: str, body: MakeTaskRequest):
        actor = authority(WRITE_CAPABILITY)
        sha = body.sha
        if sha is not None and not _SHA.match(sha):
            raise HTTPException(422, "that doesn't look like a change to make a task from")
        return answered(lambda: project_map.make_task(pid, sha=sha, path=body.path, line=body.line,
                                                      part=body.part, title=body.title, by=actor))

    @router.put("/project-map/projects/{pid}/name")
    def map_rename_part(pid: str, body: RenamePartRequest):
        actor = authority(WRITE_CAPABILITY)
        return answered(lambda: project_map.rename_part(pid, part=body.part, name=body.name, by=actor))

    def who() -> str:
        """The signed-in person this request is for: the Desktop proxy's user, the bearer principal, or local."""
        from ..api.middleware import acting_actor, current_principal
        return acting_actor() or current_principal() or "local"

    @router.get("/project-map/projects/{pid}/favourites")
    def map_favourites(pid: str):
        return answered(lambda: project_map.favourites(pid, who()))

    @router.put("/project-map/projects/{pid}/favourites")
    def map_set_favourite(pid: str, body: FavouriteRequest):
        actor = authority(WRITE_CAPABILITY)
        user = who()
        return answered(lambda: project_map.set_favourite(pid, drawing=body.drawing, starred=body.starred,
                                                          user=user, by=actor))