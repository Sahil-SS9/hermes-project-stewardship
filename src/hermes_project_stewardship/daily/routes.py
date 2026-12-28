"""The daily check's routes. In their own module, like the Roadmap's, so ``api/server.py`` carries one call.

Reads need no permission, like every other GET. Every write needs the one that archiving a project needs, and a person:
a project's own check runs a command on this computer, and almost every change here can lead to one.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Literal, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .errors import DailyCheckError, NotThere
from .service import DailyCheck
from .view import View

WRITE_CAPABILITY = "project_archive"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StartRequest(_Strict):
    projects: List[str] = Field(min_length=1, max_length=500)
    time: str = "07:00"


class SettingsRequest(_Strict):
    on: Optional[bool] = None
    time: Optional[str] = None
    wait_days: Optional[int] = None
    follow_new: Optional[bool] = None
    checks: Optional[Dict[str, bool]] = None
    tell: Optional[Dict[str, bool]] = None


class ProjectRequest(_Strict):
    watched: Optional[bool] = None
    builds: Optional[bool] = None
    replies: Optional[bool] = None
    own: Optional[bool] = None


class AsideRequest(_Strict):
    how: Literal["quiet", "week", "never"]


class OwnRequest(_Strict):
    folder: str = Field(min_length=1, max_length=1000)
    command: str = Field(min_length=1, max_length=500)


class TaskRequest(_Strict):
    bot: Optional[str] = Field(default=None, max_length=64)


def install(router: APIRouter, check: DailyCheck, *, authority: Callable[[str], str], on_change: Callable[[], None] = lambda: None) -> None:
    """Register the routes.

    ``authority`` answers who asks, and refuses who may not change anything here. ``on_change`` runs after the check was
    switched on, so the caller can start its timer.
    """
    view = View(check)

    def answered(call: Callable[[], Any]) -> Any:
        try:
            return call()
        except NotThere as exc:
            raise HTTPException(404, str(exc)) from None
        except DailyCheckError as exc:
            raise HTTPException(422, str(exc)) from None

    def may_write() -> bool:
        try:
            authority(WRITE_CAPABILITY)
        except HTTPException:
            return False
        return True

    @router.get("/daily-check")
    def daily_check(day: Optional[str] = None, first: bool = False, problem: Optional[int] = None):
        return {**answered(lambda: view.day(day, first=first, problem=problem)), "can_write": may_write()}

    @router.get("/daily-check/projects")
    def daily_projects():
        return {**view.projects(), "can_write": may_write()}

    @router.post("/daily-check/find")
    def daily_find():
        authority(WRITE_CAPABILITY)
        return {"search": check.find()}

    @router.post("/daily-check/start")
    def daily_start(body: StartRequest):
        actor = authority(WRITE_CAPABILITY)
        started = answered(lambda: check.start(body.projects, at=body.time, actor=actor))
        on_change()
        return {"started": started}

    @router.post("/daily-check/run")
    def daily_run():
        authority(WRITE_CAPABILITY)
        if not check.settings()["on"]:
            raise HTTPException(409, "the daily check is switched off")
        return {"started": check.begin()}

    @router.patch("/daily-check/settings")
    def daily_settings(body: SettingsRequest):
        actor = authority(WRITE_CAPABILITY)
        settings = answered(lambda: check.change(body.model_dump(exclude_unset=True, exclude_none=True), actor=actor))
        on_change()
        return {"settings": settings}

    @router.get("/daily-check/projects/{owner}/{name}")
    def daily_project(owner: str, name: str):
        return {**answered(lambda: view.project(f"{owner}/{name}")), "can_write": may_write()}

    @router.put("/daily-check/projects/{owner}/{name}")
    def daily_watch(owner: str, name: str, body: ProjectRequest):
        actor = authority(WRITE_CAPABILITY)
        repo = f"{owner}/{name}"
        for one in ("builds", "replies", "own"):
            wanted = getattr(body, one)
            if wanted is not None:
                answered(lambda one=one, wanted=wanted: check.switch(repo, one, wanted, actor=actor))
        if body.watched is not None:
            answered(lambda: check.watch(repo, bool(body.watched), actor=actor))
        return answered(lambda: view.project(repo))

    @router.put("/daily-check/projects/{owner}/{name}/own")
    def daily_add_own(owner: str, name: str, body: OwnRequest):
        actor = authority(WRITE_CAPABILITY)
        answered(lambda: check.add_own(f"{owner}/{name}", body.folder, body.command, actor=actor))
        return answered(lambda: view.project(f"{owner}/{name}"))

    @router.post("/daily-check/projects/{owner}/{name}/own/run")
    def daily_run_own(owner: str, name: str):
        authority(WRITE_CAPABILITY)
        return {"started": answered(lambda: check.run_own(f"{owner}/{name}"))}

    @router.delete("/daily-check/projects/{owner}/{name}/own")
    def daily_remove_own(owner: str, name: str):
        actor = authority(WRITE_CAPABILITY)
        check.remove_own(f"{owner}/{name}", actor=actor)
        return answered(lambda: view.project(f"{owner}/{name}"))

    @router.put("/daily-check/problems/{problem_id}/aside")
    def daily_aside(problem_id: int, body: AsideRequest):
        actor = authority(WRITE_CAPABILITY)
        answered(lambda: check.aside(problem_id, body.how, actor=actor))
        return {"aside": body.how}

    @router.delete("/daily-check/problems/{problem_id}/aside")
    def daily_bring_back(problem_id: int):
        actor = authority(WRITE_CAPABILITY)
        answered(lambda: check.bring_back(problem_id, actor=actor))
        return {"aside": None}

    @router.post("/daily-check/problems/{problem_id}/task")
    def daily_make_task(problem_id: int):
        actor = authority(WRITE_CAPABILITY)
        answered(lambda: check.make_task(problem_id, actor=actor))
        return {"made": True}

    @router.put("/daily-check/problems/{problem_id}/task")
    def daily_give_task(problem_id: int, body: TaskRequest):
        actor = authority(WRITE_CAPABILITY)
        answered(lambda: check.give_task(problem_id, body.bot, actor=actor))
        return {"bot": body.bot}

    @router.post("/daily-check/problems/{problem_id}/task/close")
    def daily_close_task(problem_id: int):
        actor = authority(WRITE_CAPABILITY)
        answered(lambda: check.close_task(problem_id, actor=actor))
        return {"closed": True}

    @router.delete("/daily-check/problems/{problem_id}/task")
    def daily_drop_task(problem_id: int):
        actor = authority(WRITE_CAPABILITY)
        answered(lambda: check.drop_task(problem_id, actor=actor))
        return {"made": False}
