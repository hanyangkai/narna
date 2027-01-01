"""NARNA Desktop — local Ask API for PC (no cloud required)."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel


def default_workspace() -> Path:
    env = (os.environ.get("NARNA_HOME") or os.environ.get("UAP_HOME") or "").strip()
    if env:
        return Path(env).expanduser()
    return Path.home() / ".narna"


def config_path(workspace: Path) -> Path:
    return workspace / "config.json"


def load_config(workspace: Path) -> dict[str, Any]:
    from .narna_config import load_narna_config

    return load_narna_config(workspace)


def save_config(workspace: Path, data: dict[str, Any]) -> None:
    from .narna_config import save_narna_config

    save_narna_config(data, workspace)


def static_dir() -> Path:
    """Resolve UI assets for source install and PyInstaller freeze."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        base = Path(getattr(sys, "_MEIPASS"))
        for candidate in (
            base / "uap" / "desktop_static",
            base / "desktop_static",
            base / "src" / "uap" / "desktop_static",
        ):
            if candidate.is_dir():
                return candidate
    return Path(__file__).resolve().parent / "desktop_static"


class AskBody(BaseModel):
    message: str
    sessionId: str | None = None
    mode: str = "cheap"
    challenge: bool = False
    llmProvider: str | None = None
    llmApiKey: str | None = None
    llmBaseUrl: str | None = None
    model: str | None = None
    skillId: str | None = None
    responseFormat: str | None = None
    thinking: bool = False


class ConfigBody(BaseModel):
    provider: str = "openrouter"
    apiKey: str | None = None
    baseUrl: str | None = None
    model: str | None = None


class JobBody(BaseModel):
    schedule: str
    deliverTo: str | None = None
    skillId: str | None = None


class GatewayConfigBody(BaseModel):
    gatewayEnabled: bool | None = None
    telegramBotToken: str | None = None
    discordBotToken: str | None = None
    slackBotToken: str | None = None
    discordPollChannels: str | None = None
    slackPollChannels: str | None = None


class CloudLinkBody(BaseModel):
    cloudApiKey: str | None = None
    cloudApiUrl: str | None = None
    syncAuto: bool | None = None
    deviceId: str | None = None


def _device_id(cfg: dict[str, Any], ws: Path) -> str:
    import hashlib

    did = str(cfg.get("cloudDeviceId") or "").strip()
    if did:
        return did[:64]
    seed = f"{ws.resolve()}".encode()
    did = "desktop_" + hashlib.sha256(seed).hexdigest()[:16]
    cfg["cloudDeviceId"] = did
    return did


def _install_desktop_company(app: FastAPI, ws: Path) -> None:
    """AI Company APIs for the local Desktop app. Reuses CompanyStore, not a second runtime."""

    @app.get("/v1/company-templates")
    def company_templates_list() -> dict[str, Any]:
        from uap.company_templates import list_company_templates

        rows = list_company_templates()
        return {"ok": True, "templates": rows, "count": len(rows)}

    @app.get("/v1/company-templates/{template_id}")
    def company_template_get(template_id: str) -> dict[str, Any]:
        from uap.company_templates import get_company_template

        row = get_company_template(template_id)
        if row is None:
            raise HTTPException(status_code=404, detail="template not found")
        return {"ok": True, "template": row}

    @app.get("/v1/companies")
    def companies_list() -> dict[str, Any]:
        from uap.company_store import CompanyStore

        rows = CompanyStore(ws).list_companies()
        return {"ok": True, "companies": rows, "count": len(rows)}

    @app.post("/v1/companies")
    def company_deploy(body: dict[str, Any]) -> dict[str, Any]:
        from uap.company_store import CompanyStore

        store = CompanyStore(ws)
        try:
            if body.get("templateId"):
                row = store.deploy_from_template(
                    str(body.get("templateId")),
                    name=str(body.get("name") or ""),
                    about=str(body.get("about") or ""),
                    industry=str(body.get("industry") or ""),
                    principal="desktop",
                )
            else:
                departments = body.get("departments") if isinstance(body.get("departments"), list) else []
                row = store.deploy_custom(
                    name=str(body.get("name") or ""),
                    industry=str(body.get("industry") or ""),
                    about=str(body.get("about") or ""),
                    department_names=[str(item) for item in departments],
                    principal="desktop",
                )
        except KeyError as e:
            raise HTTPException(status_code=404, detail="template not found") from e
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        snapshot = store.snapshot(row["companyId"]) or row
        return {"ok": True, "company": snapshot}

    @app.get("/v1/companies/{company_id}")
    def company_get(company_id: str) -> dict[str, Any]:
        from uap.company_store import CompanyStore

        snapshot = CompanyStore(ws).snapshot(company_id)
        if snapshot is None:
            raise HTTPException(status_code=404, detail="company not found")
        return {"ok": True, "company": snapshot}

    @app.post("/v1/companies/{company_id}/objectives")
    def company_objective_create(company_id: str, body: dict[str, Any]) -> dict[str, Any]:
        from uap.company_store import CompanyStore

        try:
            objective = CompanyStore(ws).add_objective(
                company_id,
                title=str(body.get("title") or ""),
                detail=str(body.get("detail") or ""),
            )
        except KeyError as e:
            raise HTTPException(status_code=404, detail="company not found") from e
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        return {"ok": True, "objective": objective}

    @app.post("/v1/companies/{company_id}/delegate")
    def company_delegate(company_id: str, body: dict[str, Any]) -> dict[str, Any]:
        from uap.agent_tasks import TaskStore
        from uap.company_store import CompanyStore
        from uap.narna_config import make_agent
        from uap.workforce import WorkforceStore

        store = CompanyStore(ws)
        company = store.get(company_id)
        if company is None:
            raise HTTPException(status_code=404, detail="company not found")
        objective_id = str(body.get("objectiveId") or "")
        objective = next((item for item in company.get("objectives") or [] if item.get("objectiveId") == objective_id), None)
        if objective is None:
            title = str(body.get("title") or "").strip()
            if not title:
                raise HTTPException(status_code=400, detail="objectiveId or title is required")
            try:
                objective = store.add_objective(company_id, title=title, detail=str(body.get("detail") or ""))
            except ValueError as e:
                raise HTTPException(status_code=400, detail=str(e)) from e
            company = store.get(company_id) or company

        tasks = TaskStore(ws)
        task_ids: list[str] = []
        for dept in company.get("departments") or []:
            created = tasks.create(
                title=f"{dept.get('name')}: {objective['title']}"[:160],
                detail=(
                    f"Company {company.get('name')} · objective {objective['objectiveId']}\n"
                    f"{objective.get('detail') or objective['title']}\n"
                    "Prepare work, cite evidence, and wait for approval before external actions."
                ),
                assignee=str((dept.get("agentIds") or [None])[0] or "") or None,
            )
            task_ids.append(str(created["taskId"]))

        try:
            delegation = store.record_delegation(
                company_id,
                objective_id=str(objective["objectiveId"]),
                task_ids=task_ids,
                workforce_run_id=None,
            )
        except (KeyError, ValueError) as e:
            raise HTTPException(status_code=400, detail=str(e)) from e

        if body.get("runWorkforce", True):
            from uap.company_execution import execute_company_objective
            from uap.metered_router import MeteredRouter

            metered = MeteredRouter(
                make_agent(ws).router,
                ws,
                kind="company",
                company_id=company_id,
                session_id=str(delegation["delegationId"]),
            )

            def _ask(prompt: str, skill_id: str | None = None) -> dict[str, Any]:
                agent = make_agent(ws)
                agent.router = metered
                return agent.ask(
                    prompt,
                    channel="company-ceo",
                    capture_skill=False,
                    principal="desktop",
                    skill_id=skill_id,
                )

            def _run() -> None:
                try:
                    execute_company_objective(
                        ws,
                        company_id,
                        objective=objective,
                        task_ids=task_ids,
                        delegation_id=str(delegation["delegationId"]),
                        ask_fn=_ask,
                        router=metered,
                    )
                except Exception:
                    return

            if body.get("background", True):
                import threading

                threading.Thread(target=_run, name="desktop-company-ceo-run", daemon=True).start()
            else:
                _run()
        return {
            "ok": True,
            "objective": objective,
            "delegation": delegation,
            "company": store.snapshot(company_id),
        }


_LOCAL_NAMES = {"127.0.0.1", "localhost", "::1"}


def _host_name(value: str) -> str:
    from urllib.parse import urlsplit

    try:
        return (urlsplit(value if "//" in value else f"//{value}").hostname or "").lower()
    except ValueError:
        return ""


def from_this_computer(request: Request) -> bool:
    return bool(request.client) and request.client.host in _LOCAL_NAMES


def _guard_local_api(app: FastAPI, bind_host: str) -> None:
    """Keep web pages in the person's browser away from the agent, which can read shared folders.

    The app's own page is the only one that may call it. A page elsewhere sends its own Origin, and
    a page that points its name at 127.0.0.1 sends that name as Host.
    """
    local_only = bind_host in _LOCAL_NAMES

    @app.middleware("http")
    async def guard(request: Request, call_next: Any) -> Any:
        host = request.headers.get("host") or ""
        origin = request.headers.get("origin")
        # "testserver" is the name the test client sends. It is not a name a web page can have.
        if local_only and _host_name(host) not in _LOCAL_NAMES | {"testserver"}:
            return JSONResponse({"detail": "forbidden host"}, status_code=403)
        if origin is not None and origin.partition("//")[2].lower() != host.lower():
            return JSONResponse({"detail": "forbidden origin"}, status_code=403)
        return await call_next(request)


def create_app(*, workspace: Path | None = None, runtime: Any | None = None, host: str = "127.0.0.1") -> FastAPI:
    ws = Path(workspace) if workspace else default_workspace()
    ws.mkdir(parents=True, exist_ok=True)
    assets = static_dir()

    app = FastAPI(title="NARNA Desktop", version="0.2.0")
    _guard_local_api(app, host)
    from uap import computer_access

    computer_access.activate(ws)
    app.state.workspace = ws
    app.state.runtime = runtime

    @app.get("/v1/health")
    def health() -> dict[str, Any]:
        try:
            from narna import __version__ as app_version
        except Exception:
            app_version = "0.2.1"
        cfg = load_config(ws)
        browser_cfg = cfg.get("browserEnabled")
        if browser_cfg is None:
            browser_on = str(os.environ.get("UAP_BROWSER_ENABLED") or "").lower() in {
                "1",
                "true",
                "yes",
                "on",
            }
        else:
            browser_on = bool(browser_cfg)
        from uap.browser_session import browser_ready

        browser = browser_ready()
        return {
            "ok": True,
            "mode": "desktop",
            "version": app_version,
            "workspace": str(ws),
            "frozen": bool(getattr(sys, "frozen", False)),
            "shellBackend": (
                os.environ.get("UAP_SHELL_BACKEND") or cfg.get("shellBackend") or "local"
            ),
            "browserEnabled": browser_on,
            "browser": browser,
            "daemon": (ws / "desktop.pid").is_file(),
            "skillsIndexDefault": os.environ.get(
                "UAP_SKILL_HUB_INDEX_URL",
                "https://raw.githubusercontent.com/hanyangkai/narna/main/skills/public-index.json",
            ),
            "standard": "NGS-0029-desktop",
        }

    @app.get("/v1/desktop/config")
    def get_config() -> dict[str, Any]:
        cfg = load_config(ws)
        key = str(cfg.get("apiKey") or "")
        masked = (key[:4] + "…" + key[-4:]) if len(key) > 8 else ("***" if key else "")
        return {
            "ok": True,
            "provider": cfg.get("provider") or "openrouter",
            "hasKey": bool(key),
            "maskedKey": masked,
            "baseUrl": cfg.get("baseUrl"),
            "model": cfg.get("model"),
            "workspace": str(ws),
        }

    @app.put("/v1/desktop/config")
    def put_config(body: ConfigBody) -> dict[str, Any]:
        cfg = load_config(ws)
        cfg["provider"] = (body.provider or "openrouter").lower()
        if body.apiKey is not None:
            cfg["apiKey"] = body.apiKey.strip()
        if body.baseUrl is not None:
            cfg["baseUrl"] = body.baseUrl.strip() or None
        if body.model is not None:
            cfg["model"] = body.model.strip() or None
        key = str(cfg.get("apiKey") or "").strip()
        if key:
            from uap.model_router import infer_provider

            inferred = infer_provider(key, str(cfg.get("provider") or "openrouter"))
            if inferred != cfg["provider"]:
                cfg["provider"] = inferred
                cfg["baseUrl"] = None
        save_config(ws, cfg)
        return {"ok": True, **get_config()}

    @app.post("/v1/agent/ask")
    def agent_ask(body: AskBody, request: Request) -> dict[str, Any]:
        from uap.narna_config import make_agent

        cfg = load_config(ws)
        provider = (body.llmProvider or cfg.get("provider") or "openrouter").lower()
        api_key = (body.llmApiKey or cfg.get("apiKey") or "").strip() or None
        base_url = body.llmBaseUrl or cfg.get("baseUrl") or None
        if body.llmProvider or body.llmApiKey or body.llmBaseUrl or body.model:
            from uap.model_router import ModelRouter, infer_provider

            if not api_key:
                provider = "mock"
            else:
                provider = infer_provider(api_key, provider)
            models: dict[str, str] = {}
            model = body.model or cfg.get("model")
            if model:
                models = {"cheap": str(model), "reason": str(model), "challenge": str(model)}
            router = ModelRouter(
                provider=provider,
                api_key=api_key,
                base_url=base_url,
                models=models or None,
            )
            from uap.narna_agent import NarnaAgent

            agent = NarnaAgent(workspace=ws, router=router)
        else:
            agent = make_agent(ws)
        computer_access.begin_request()
        try:
            out = agent.ask(
                body.message,
                session_id=body.sessionId,
                use_tools=True,
                challenge=bool(body.challenge),
                mode=body.mode or "cheap",
                # A phone or another machine on the network does not get the shared folders.
                channel="desktop" if from_this_computer(request) else "desktop-remote",
                principal="desktop",
                skill_id=body.skillId,
                response_format=body.responseFormat,
                thinking=bool(body.thinking),
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        except Exception as e:
            raise HTTPException(status_code=502, detail=str(e)) from e
        from uap.ask_audit import ask_completed_payload
        from uap.audit_chain import AuditChain
        from uap.cost_ledger import record_ask_cost

        record_ask_cost(ws, out, provider=str(getattr(agent.router, "provider", "") or "mock"))
        AuditChain(ws).append(
            kind="ask.completed",
            payload=ask_completed_payload(out, principal="desktop"),
        )
        return {"ok": True, **out}

    @app.get("/v1/agent/sessions")
    def agent_sessions_list(q: str | None = None, limit: int = 50, archived: bool = False, folder: str | None = None) -> dict[str, Any]:
        from uap.agent_session import AgentSessionStore

        sessions = AgentSessionStore(ws).list_sessions(query=q, limit=limit, include_archived=archived, folder=folder)
        return {"ok": True, "sessions": sessions, "count": len(sessions)}

    @app.get("/v1/agent/sessions/{session_id}")
    def agent_session_get(session_id: str) -> dict[str, Any]:
        from uap.agent_session import AgentSessionStore

        row = AgentSessionStore(ws).get(session_id)
        if not row:
            raise HTTPException(status_code=404, detail="session not found")
        return {"ok": True, "session": row}

    @app.patch("/v1/agent/sessions/{session_id}")
    def agent_session_rename(session_id: str, body: dict[str, Any]) -> dict[str, Any]:
        from uap.agent_session import AgentSessionStore

        store = AgentSessionStore(ws)
        try:
            row = None
            if "title" in body:
                row = store.rename(session_id, str(body.get("title") or ""))
            if "archived" in body or "folder" in body:
                row = store.organize(
                    session_id,
                    archived=bool(body.get("archived")) if "archived" in body else None,
                    folder=str(body.get("folder") or "") if "folder" in body else None,
                )
            if row is None and "title" not in body and "archived" not in body and "folder" not in body:
                raise ValueError("title, archived, or folder is required")
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        if not row:
            raise HTTPException(status_code=404, detail="session not found")
        return {"ok": True, "session": row}

    @app.delete("/v1/agent/sessions/{session_id}")
    def agent_session_delete(session_id: str) -> dict[str, Any]:
        from uap.agent_session import AgentSessionStore

        if not AgentSessionStore(ws).delete(session_id):
            raise HTTPException(status_code=404, detail="session not found")
        return {"ok": True, "sessionId": session_id}

    @app.get("/v1/agent/templates")
    def agent_templates_list() -> dict[str, Any]:
        from uap.agent_templates import list_templates

        templates = list_templates()
        return {"ok": True, "templates": templates, "count": len(templates)}

    @app.post("/v1/agent/templates/{template_id}/install")
    def agent_template_install(template_id: str) -> dict[str, Any]:
        from uap.agent_templates import install_template

        try:
            out = install_template(ws, template_id)
        except KeyError as e:
            raise HTTPException(status_code=404, detail="template not found") from e
        return {"ok": True, **out}

    @app.post("/v1/agent/skills")
    def agent_skill_create(body: dict[str, Any]) -> dict[str, Any]:
        from uap.agent_skills import SkillStore

        name = str(body.get("name") or "").strip()
        skill_body = str(body.get("body") or "").strip()
        if not name or not skill_body:
            raise HTTPException(status_code=400, detail="name and body are required")
        skill = SkillStore(ws).save(name=name[:80], body=skill_body[:20000], tags=["agent-builder"])
        return {"ok": True, "skill": skill}

    @app.delete("/v1/agent/skills/{skill_id}")
    def agent_skill_delete(skill_id: str) -> dict[str, Any]:
        from uap.agent_skills import SkillStore

        if not SkillStore(ws).delete(skill_id):
            raise HTTPException(status_code=404, detail="skill not found")
        return {"ok": True, "skillId": skill_id}

    @app.get("/v1/agent/projects")
    def agent_projects_list() -> dict[str, Any]:
        from uap.agent_projects import ProjectStore

        projects = ProjectStore(ws).list_projects()
        return {"ok": True, "projects": projects, "count": len(projects)}

    @app.post("/v1/agent/projects")
    def agent_project_create(body: dict[str, Any]) -> dict[str, Any]:
        from uap.agent_projects import ProjectStore

        try:
            project = ProjectStore(ws).create(
                name=str(body.get("name") or ""),
                goal=str(body.get("goal") or ""),
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        return {"ok": True, "project": project}

    @app.patch("/v1/agent/projects/{project_id}")
    def agent_project_update(project_id: str, body: dict[str, Any]) -> dict[str, Any]:
        from uap.agent_projects import ProjectStore

        try:
            project = ProjectStore(ws).update(
                project_id,
                name=str(body["name"]) if "name" in body else None,
                goal=str(body["goal"]) if "goal" in body else None,
                status=str(body["status"]) if "status" in body else None,
                session_id=str(body["sessionId"]) if "sessionId" in body else None,
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        if not project:
            raise HTTPException(status_code=404, detail="project not found")
        return {"ok": True, "project": project}

    @app.get("/v1/agent/status")
    def agent_status() -> dict[str, Any]:
        from uap.narna_config import make_agent

        cfg = load_config(ws)
        agent = make_agent(ws)
        tools = agent.tools.specs()
        skills = agent.skills.list_skills()
        return {
            "ok": True,
            "hasKey": bool(cfg.get("apiKey")),
            "provider": cfg.get("provider") or "mock",
            "model": cfg.get("model"),
            "toolCount": len(tools),
            "skillCount": len(skills),
            "workspace": str(ws),
            "shellBackend": os.environ.get("UAP_SHELL_BACKEND") or cfg.get("shellBackend") or "local",
            "browserEnabled": bool(cfg.get("browserEnabled")),
            "standard": "NGS-0029-desktop-agent",
        }

    @app.get("/v1/agent/tools")
    def agent_tools() -> dict[str, Any]:
        from uap.narna_config import make_agent

        agent = make_agent(ws)
        return {"ok": True, "tools": agent.tools.specs()}

    @app.get("/v1/agent/skills")
    def agent_skills() -> dict[str, Any]:
        from uap.narna_config import make_agent

        agent = make_agent(ws)
        return {"ok": True, "skills": agent.skills.list_skills()[:50]}

    @app.post("/v1/policy/evaluate")
    def policy_evaluate(body: dict[str, Any]) -> dict[str, Any]:
        from uap.policy import PolicyEngine

        permission = str(body.get("permission") or "").strip()
        if not permission:
            raise HTTPException(status_code=400, detail="permission required")
        decision = PolicyEngine(ws).evaluate(
            policy_ref=str(body.get("policyRef") or "local-default@0.0.0"),
            agent_permissions=body.get("grants") if isinstance(body.get("grants"), list) else [],
            permission=permission,
            parameters=body.get("parameters") if isinstance(body.get("parameters"), dict) else {},
            agent_id=str(body.get("agentId") or "desktop"),
            run_id=str(body.get("runId") or "desktop"),
        )
        return {"ok": True, "decision": decision}

    @app.get("/v1/agent/traces")
    def agent_traces(limit: int = 20) -> dict[str, Any]:
        from uap.decision_trace import DecisionTraceStore

        rows = DecisionTraceStore(ws).list_traces(limit=min(limit, 100))
        return {"ok": True, "traces": rows, "count": len(rows)}

    @app.get("/v1/agent/jobs")
    def agent_jobs_list() -> dict[str, Any]:
        from uap.agent_jobs import AgentJobStore

        jobs = AgentJobStore(ws).list_jobs()
        return {"ok": True, "jobs": jobs, "count": len(jobs)}

    @app.post("/v1/agent/jobs")
    def agent_jobs_create(body: JobBody) -> dict[str, Any]:
        from uap.agent_jobs import AgentJobStore
        from uap.nl_cron import parse_nl_schedule

        try:
            parsed = parse_nl_schedule(body.schedule)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        deliver = body.deliverTo or parsed.get("deliverTo")
        row = AgentJobStore(ws).create(
            prompt=str(parsed.get("prompt") or body.schedule),
            every_minutes=parsed.get("everyMinutes"),
            run_at=parsed.get("runAt"),
            channel=str(parsed.get("channel") or "job"),
            deliver_to=str(deliver) if deliver else None,
            skill_id=body.skillId,
        )
        return {"ok": True, "job": row}

    @app.delete("/v1/agent/jobs/{job_id}")
    def agent_jobs_delete(job_id: str) -> dict[str, Any]:
        from uap.agent_jobs import AgentJobStore

        store = AgentJobStore(ws)
        if not store.delete(job_id):
            raise HTTPException(status_code=404, detail="job not found")
        return {"ok": True, "jobId": job_id, "deleted": True}

    def _local_channels() -> dict[str, Any]:
        status = gateway_status()
        raw = status.get("channels") or {}
        if isinstance(raw, dict) and isinstance(raw.get("channels"), dict):
            raw = raw["channels"]
        if isinstance(raw, dict):
            return raw
        return {}

    def _cloud_link() -> tuple[str, str]:
        from uap.cloud_client import default_cloud_url

        cfg = load_config(ws)
        key = str(cfg.get("cloudApiKey") or "").strip()
        base = str(cfg.get("cloudApiUrl") or default_cloud_url()).strip()
        return key, base

    @app.get("/v1/desktop/social")
    def desktop_social() -> dict[str, Any]:
        from uap.cloud_client import cloud_get

        key, base = _cloud_link()
        out: dict[str, Any] = {
            "ok": True,
            "linked": bool(key),
            "channels": _local_channels(),
            "shops": [],
            "pages": [],
            "posts": [],
            "conversations": [],
            "comments": [],
        }
        if not key:
            out["note"] = "Liên kết NARNA Cloud để mở Page, bài đăng và hộp thư của shop."
            return out
        shops = cloud_get(path="/v1/shop/shops", api_key=key, base_url=base)
        if not isinstance(shops, dict) or shops.get("ok") is False:
            out["ok"] = False
            out["error"] = (shops.get("error") if isinstance(shops, dict) else None) or "Không đọc được shop trên Cloud."
            return out
        rows = shops.get("shops") or []
        out["shops"] = rows
        if not rows:
            out["note"] = "Cloud chưa có shop. Tạo shop trên web rồi mở lại Mạng xã hội."
            return out
        shop_id = rows[0].get("id")
        prefix = f"/v1/shop/shops/{shop_id}"
        for field, path in (
            ("pages", "/pages"),
            ("posts", "/posts"),
            ("conversations", "/conversations"),
            ("comments", "/comments"),
        ):
            payload = cloud_get(path=prefix + path, api_key=key, base_url=base)
            if isinstance(payload, list):
                out[field] = payload
                continue
            if not isinstance(payload, dict) or payload.get("ok") is False:
                out[field] = []
                out["error"] = (payload.get("error") if isinstance(payload, dict) else None) or out.get("error")
                continue
            out[field] = payload.get(field) or []
        out["shopId"] = shop_id
        out["shopName"] = rows[0].get("name")
        return out

    @app.post("/v1/desktop/social/posts")
    def desktop_social_post(body: dict[str, Any]) -> dict[str, Any]:
        from uap.cloud_client import cloud_get, cloud_post

        key, base = _cloud_link()
        if not key:
            raise HTTPException(status_code=400, detail="Link NARNA Cloud API key in Cloud tab")
        message = str(body.get("message") or "").strip()
        if not message:
            raise HTTPException(status_code=400, detail="message is required")
        shops = cloud_get(path="/v1/shop/shops", api_key=key, base_url=base)
        rows = shops.get("shops") or []
        if shops.get("ok") is False or not rows:
            raise HTTPException(status_code=400, detail=str(shops.get("error") or "Chưa có shop trên Cloud."))
        shop_id = rows[0].get("id")
        created = cloud_post(
            path=f"/v1/shop/shops/{shop_id}/posts",
            api_key=key,
            base_url=base,
            body={"message": message},
        )
        if created.get("ok") is False:
            raise HTTPException(status_code=int(created.get("status") or 502), detail=str(created.get("error") or "Không soạn được bài."))
        return {"ok": True, **created}

    @app.get("/v1/gateway/status")
    def gateway_status() -> dict[str, Any]:
        if runtime is not None:
            return runtime.status()
        from uap.gateway_config import gateway_config_masked
        from uap.channels.registry import channels_status

        return {
            "ok": True,
            "config": gateway_config_masked(ws),
            "channels": channels_status(),
            "runtime": {"gatewayThread": False},
        }

    @app.post("/v1/gateway/restart")
    def gateway_restart() -> dict[str, Any]:
        if runtime is None:
            raise HTTPException(status_code=503, detail="desktop runtime not attached")
        return runtime.restart_gateway()

    @app.get("/v1/gateway/config")
    def gateway_config_get() -> dict[str, Any]:
        from uap.gateway_config import gateway_config_masked

        return {"ok": True, **gateway_config_masked(ws)}

    @app.put("/v1/gateway/config")
    def gateway_config_put(body: GatewayConfigBody) -> dict[str, Any]:
        from uap.gateway_config import apply_gateway_to_env, gateway_config_masked, save_gateway_config

        data = body.model_dump(exclude_none=True)
        save_gateway_config(data, ws)
        apply_gateway_to_env(ws)
        note = "Saved"
        if runtime is not None and data.get("gatewayEnabled"):
            try:
                runtime.restart_gateway()
                note = "Saved + gateway restarted"
            except Exception as e:
                note = f"Saved (restart failed: {e})"
        return {"ok": True, **gateway_config_masked(ws), "note": note}

    @app.get("/v1/browser/status")
    def browser_status() -> dict[str, Any]:
        from uap.browser_session import browser_ready

        return {"ok": True, **browser_ready()}

    @app.post("/v1/browser/setup")
    def browser_setup() -> dict[str, Any]:
        from uap.browser_session import setup_browser

        out = setup_browser()
        if out.get("ok"):
            cfg = load_config(ws)
            cfg["browserEnabled"] = True
            save_config(ws, cfg)
            os.environ["UAP_BROWSER_ENABLED"] = "1"
        return out

    @app.get("/v1/desktop/computer")
    def computer_state(request: Request) -> dict[str, Any]:
        """Shown on the permission page. Changes go through the app window only, see DesktopBridge."""
        if not from_this_computer(request):
            raise HTTPException(status_code=403, detail="only on this computer")
        return {"ok": True, **computer_access.state(ws)}

    @app.post("/v1/desktop/computer/stop")
    def computer_stop() -> dict[str, Any]:
        """Stopping only takes something away, so it needs no permission dialog."""
        computer_access.stop()
        return {"ok": True}

    @app.get("/v1/desktop/workspace")
    def get_workspace_target() -> dict[str, Any]:
        cfg = load_config(ws)
        url = str(cfg.get("workspaceUrl") or os.environ.get("NARNA_WORKSPACE_URL") or "").strip()
        return {
            "ok": True,
            "mode": str(cfg.get("desktopMode") or "agent"),
            "workspaceUrl": url,
            "agentUrl": "/",
        }

    @app.put("/v1/desktop/workspace")
    def put_workspace_target(body: dict[str, Any]) -> dict[str, Any]:
        cfg = load_config(ws)
        mode = str(body.get("mode") or cfg.get("desktopMode") or "agent").strip()
        if mode not in ("agent", "workspace"):
            raise HTTPException(status_code=400, detail="mode must be agent or workspace")
        url = str(body.get("workspaceUrl") or "").strip()
        if url and not (url.startswith("https://") or url.startswith("http://127.0.0.1") or url.startswith("http://localhost")):
            raise HTTPException(status_code=400, detail="workspace URL must be https, or local http")
        cfg["desktopMode"] = mode
        cfg["workspaceUrl"] = url
        save_config(ws, cfg)
        return get_workspace_target()

    @app.get("/business")
    def business_launcher() -> HTMLResponse:
        return HTMLResponse("""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>NARNA Business</title>
<style>
body{font-family:sans-serif;background:#f4f7fa;color:#0f172a;margin:40px auto;max-width:560px}
label,input,button{display:block;width:100%;margin:8px 0;font:inherit}
input,button{padding:10px;border-radius:8px;border:1px solid #cbd5e1}
button{background:#0e4a5c;color:#fff;border:0;cursor:pointer}
a{color:#0e4a5c}
</style></head><body>
<h1>NARNA</h1>
<p>Open the same business workspace used by the web app. The local agent stays available for offline Ask.</p>
<label>Workspace URL <input id="url" placeholder="https://narna.org/shop"></label>
<button id="save" type="button">Save and open workspace</button>
<p><a href="/">Open local agent</a></p>
<script>
async function load(){const r=await fetch('/v1/desktop/workspace');const j=await r.json();document.getElementById('url').value=j.workspaceUrl||'';if(j.mode==='workspace'&&j.workspaceUrl){location.replace(j.workspaceUrl);}}
document.getElementById('save').onclick=async()=>{
  const workspaceUrl=document.getElementById('url').value.trim();
  const r=await fetch('/v1/desktop/workspace',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({mode:'workspace',workspaceUrl})});
  if(!r.ok){alert('Could not save the workspace URL');return;}
  if(workspaceUrl) location.href=workspaceUrl;
};
load();
</script></body></html>""")

    @app.get("/v1/desktop/update")
    def desktop_update() -> dict[str, Any]:
        from uap.desktop_update import check_update

        return check_update()

    @app.post("/v1/desktop/update/apply")
    def desktop_update_apply() -> dict[str, Any]:
        from uap.desktop_update import apply_update

        return apply_update(workspace=ws)

    @app.post("/v1/desktop/update/download")
    def desktop_update_download() -> dict[str, Any]:
        from uap.desktop_update import download_update

        return download_update(str(ws / "updates"))

    @app.post("/v1/desktop/update/install")
    def desktop_update_install() -> dict[str, Any]:
        from uap.desktop_update import install_update

        return install_update(str(ws / "updates"), relaunch=True)

    @app.get("/v1/desktop/tray")
    def desktop_tray() -> dict[str, Any]:
        from uap.desktop_tray import tray_status

        return tray_status()

    @app.get("/v1/agent/memory")
    def agent_memory_status() -> dict[str, Any]:
        from uap.agent_memory_fts import AgentMemoryFTS
        from uap.agent_memory_md import AgentMemoryMd

        md = AgentMemoryMd(ws)
        fts = AgentMemoryFTS(ws)
        return {
            "ok": True,
            "turns": fts.turn_count(),
            "lessons": fts.lesson_count(),
            "profileKeys": list(fts.get_profile().keys()),
            "memoryMdChars": len(md.read_memory(max_chars=100000)),
            "userMdChars": len(md.read_user(max_chars=100000)),
            "projectMdChars": len(md.read_project(max_chars=100000)),
            "paths": {
                "memory": str(md.memory_path),
                "user": str(md.user_path),
                "project": str(md.project_path),
            },
        }

    @app.get("/v1/desktop/cloud")
    def desktop_cloud_status() -> dict[str, Any]:
        from uap.cloud_client import cloud_billing_status, cloud_sync_status, default_cloud_url

        cfg = load_config(ws)
        key = str(cfg.get("cloudApiKey") or "").strip()
        base = str(cfg.get("cloudApiUrl") or default_cloud_url()).strip()
        did = _device_id(cfg, ws)
        save_config(ws, cfg)
        out: dict[str, Any] = {
            "ok": True,
            "linked": bool(key),
            "cloudApiUrl": base,
            "deviceId": did,
            "syncAuto": bool(cfg.get("cloudSyncAuto")),
            "maskedCloudKey": (key[:12] + "…") if len(key) > 16 else ("***" if key else ""),
            "plan": None,
            "isPro": False,
            "features": None,
            "lastSyncAt": cfg.get("cloudLastSyncAt"),
        }
        if not key:
            return out
        billing = cloud_billing_status(api_key=key, base_url=base)
        sync = cloud_sync_status(api_key=key, base_url=base)
        if billing.get("ok", True) and "plan" in billing:
            out["plan"] = billing.get("plan")
            out["isPro"] = bool(billing.get("isPro") or billing.get("features", {}).get("isPro"))
            out["planExpiresAt"] = billing.get("planExpiresAt")
            out["features"] = billing.get("features")
        elif billing.get("error"):
            out["cloudError"] = billing.get("error")
        if sync.get("ok", True):
            out["sync"] = {
                "lastPushAt": sync.get("lastPushAt"),
                "pushesInPeriod": sync.get("pushesInPeriod"),
                "pushLimit": sync.get("pushLimit"),
                "cloudSync": sync.get("cloudSync"),
            }
        return out

    @app.put("/v1/desktop/cloud")
    def desktop_cloud_link(body: CloudLinkBody) -> dict[str, Any]:
        cfg = load_config(ws)
        if body.cloudApiKey is not None:
            cfg["cloudApiKey"] = body.cloudApiKey.strip()
        if body.cloudApiUrl is not None:
            cfg["cloudApiUrl"] = body.cloudApiUrl.strip() or None
        if body.syncAuto is not None:
            cfg["cloudSyncAuto"] = bool(body.syncAuto)
        if body.deviceId:
            cfg["cloudDeviceId"] = body.deviceId.strip()[:64]
        save_config(ws, cfg)
        return desktop_cloud_status()

    @app.post("/v1/desktop/cloud/sync/push")
    def desktop_cloud_sync_push() -> dict[str, Any]:
        from uap.cloud_client import cloud_sync_push, collect_sync_bundle, default_cloud_url

        cfg = load_config(ws)
        key = str(cfg.get("cloudApiKey") or "").strip()
        if not key:
            raise HTTPException(status_code=400, detail="Link NARNA Cloud API key in Cloud Pro tab")
        base = str(cfg.get("cloudApiUrl") or default_cloud_url()).strip()
        did = _device_id(cfg, ws)
        bundle = collect_sync_bundle(ws, device_id=did)
        out = cloud_sync_push(api_key=key, base_url=base, bundle=bundle)
        if not out.get("ok", True) and out.get("error"):
            raise HTTPException(status_code=int(out.get("status") or 402), detail=str(out["error"]))
        from datetime import datetime, timezone

        cfg["cloudLastSyncAt"] = datetime.now(timezone.utc).isoformat()
        save_config(ws, cfg)
        return {"ok": True, **out}

    @app.post("/v1/desktop/cloud/sync/pull")
    def desktop_cloud_sync_pull() -> dict[str, Any]:
        from uap.cloud_client import apply_sync_pull, cloud_sync_pull, default_cloud_url

        cfg = load_config(ws)
        key = str(cfg.get("cloudApiKey") or "").strip()
        if not key:
            raise HTTPException(status_code=400, detail="Link NARNA Cloud API key first")
        base = str(cfg.get("cloudApiUrl") or default_cloud_url()).strip()
        did = _device_id(cfg, ws)
        pulled = cloud_sync_pull(api_key=key, base_url=base, device_id=did)
        if not pulled.get("ok", True) and pulled.get("error"):
            raise HTTPException(status_code=int(pulled.get("status") or 402), detail=str(pulled["error"]))
        applied = apply_sync_pull(ws, pulled) if not pulled.get("empty") else {}
        return {"ok": True, "pulled": pulled, "applied": applied}

    from uap.desktop_os import install_desktop_os

    install_desktop_os(app, ws)
    try:
        from uap.run_engine import resume_open_runs

        resume_open_runs(ws)
    except Exception:
        pass
    _install_desktop_company(app, ws)

    @app.get("/")
    def index() -> HTMLResponse:
        html = assets / "index.html"
        if html.is_file():
            banner = (
                '<p style="margin:0;padding:10px 16px;background:#e6f7fa;font:14px sans-serif">'
                '<a href="/business">Open business workspace</a> · local agent stays on this page</p>'
            )
            return HTMLResponse(html.read_text(encoding="utf-8-sig").replace("<body>", "<body>\n" + banner, 1))
        return HTMLResponse("<h1>NARNA Desktop</h1><p>UI missing.</p>")

    @app.get("/ask")
    def ask_page() -> HTMLResponse:
        return index()

    @app.get("/favicon.ico")
    def favicon() -> Any:
        icon = assets / "favicon.svg"
        if icon.is_file():
            return FileResponse(icon, media_type="image/svg+xml")
        return JSONResponse({"ok": False}, status_code=404)

    return app
