from contextlib import asynccontextmanager
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
import shutil
import os
from uuid import uuid4

from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse
from langgraph.checkpoint.sqlite import SqliteSaver
from sqlalchemy import update
from sqlalchemy.orm import Session

from bioresearch_agent.agent.graph import execute_research_workflow
from bioresearch_agent.database.models import ResearchRun, SessionLocal, engine, get_db, get_run, init_db
from bioresearch_agent.settings import DATA_ROOT, RESULTS_ROOT
from bioresearch_agent.schemas.research import ResearchPlan, ResearchRequest, RunApproval, RunResponse
from bioresearch_agent.skills.default_registry import default_registry
from bioresearch_agent.skills.literature.pubmed import PubMedError
from bioresearch_agent.skills.literature.schemas import PubMedSearchRequest, PubMedSearchResponse
from bioresearch_agent.skills.literature.service import get_persisted_search, search_and_persist
from bioresearch_agent.skills.registry import SkillError, SkillExecution
from bioresearch_agent.security.rate_limit import ProcessRateLimiter

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("bioresearch_agent")


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    with SessionLocal() as session:
        session.execute(update(ResearchRun).where(ResearchRun.status.in_(["pending", "running"])).values(status="interrupted"))
        session.commit()
    with SqliteSaver.from_conn_string(engine.url.database) as checkpointer:
        app.state.checkpointer = checkpointer
        yield


app = FastAPI(title="BioResearch Agent", version="0.2.0", description="Reproducible life-science research workflow", lifespan=lifespan)


class ExpensiveRouteRateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(self, app):
        super().__init__(app)
        limit = int(os.getenv("BIORESEARCH_API_RATE_LIMIT_PER_MINUTE", "60"))
        self.limiter = ProcessRateLimiter(limit=limit, window_seconds=60)

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        limited = request.method == "POST" and (
            path in {"/runs", "/runs/upload", "/literature/search"}
            or (path.startswith("/skills/") and path.endswith("/execute"))
        )
        if limited:
            client = request.client.host if request.client else "unknown"
            allowed, retry_after = self.limiter.allow(client)
            if not allowed:
                return JSONResponse(
                    status_code=429, content={"detail": "Request limit reached; retry later."},
                    headers={"Retry-After": str(retry_after)},
                )
        return await call_next(request)


app.add_middleware(ExpensiveRouteRateLimitMiddleware)

MAX_UPLOAD_BYTES = 100 * 1024 * 1024


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/workbench", response_class=HTMLResponse, include_in_schema=False)
def workbench():
    page = Path(__file__).resolve().parents[2] / "frontend" / "index.html"
    return HTMLResponse(page.read_text(encoding="utf-8"))


@app.get("/skills")
def list_skills():
    return [manifest.model_dump(mode="json") for manifest in default_registry.manifests()]


@app.post("/skills/{skill_name}/execute", response_model=SkillExecution)
def execute_skill(skill_name: str, payload: dict, session: Session = Depends(get_db)):
    try:
        return default_registry.execute(skill_name, payload, context=session)
    except SkillError as exc:
        if exc.code == "skill_not_found":
            status_code = 404
        elif exc.code.startswith("ncbi_"):
            status_code = 502
        elif exc.code == "skill_schema_validation":
            status_code = 422
        else:
            status_code = 500
        raise HTTPException(status_code=status_code, detail={"code": exc.code, "message": str(exc), "trace": exc.trace}) from exc


@app.post("/runs", response_model=RunResponse, status_code=202)
def create_research_run(payload: ResearchRequest, background_tasks: BackgroundTasks, session: Session = Depends(get_db)):
    run = ResearchRun(request=payload.request.strip(), request_json=payload.model_dump_json(), status="pending")
    session.add(run)
    session.commit()
    session.refresh(run)
    background_tasks.add_task(_process_run, run.id)
    return _run_response(run, session)


@app.post("/runs/upload", response_model=RunResponse, status_code=202)
async def create_run_from_upload(
    background_tasks: BackgroundTasks,
    request: str = Form(..., min_length=10, max_length=4000),
    control_group: str = Form(..., min_length=1, max_length=100),
    treatment_group: str = Form(..., min_length=1, max_length=100),
    organism: str = Form(..., min_length=1, max_length=100),
    condition_column: str = Form("condition", min_length=1, max_length=100),
    blocking_column: str | None = Form(None, max_length=100),
    literature_query: str | None = Form(None, max_length=1000),
    enable_enrichment: bool = Form(False),
    counts_file: UploadFile = File(...),
    metadata_file: UploadFile = File(...),
    session: Session = Depends(get_db),
):
    if control_group == treatment_group:
        raise HTTPException(status_code=422, detail="Control and treatment groups must differ")
    for upload in (counts_file, metadata_file):
        if Path(upload.filename or "").suffix.lower() != ".tsv":
            raise HTTPException(status_code=415, detail="Only .tsv count and metadata files are accepted")
    upload_id = str(uuid4())
    upload_dir = (DATA_ROOT / "uploads" / upload_id).resolve()
    upload_dir.mkdir(parents=True, exist_ok=False)
    saved_paths = []
    try:
        for upload, stored_name in ((counts_file, "counts.tsv"), (metadata_file, "metadata.tsv")):
            target = upload_dir / stored_name
            total = 0
            with target.open("wb") as output:
                while chunk := await upload.read(1024 * 1024):
                    total += len(chunk)
                    if total > MAX_UPLOAD_BYTES:
                        raise HTTPException(status_code=413, detail="Each uploaded TSV must be 100 MB or smaller")
                    output.write(chunk)
            saved_paths.append(target)
        payload = ResearchRequest(
            request=request.strip(), literature_query=literature_query.strip() or None if literature_query is not None else None,
            analysis_config={
                "counts_file": str(saved_paths[0]), "metadata_file": str(saved_paths[1]),
                "condition_column": condition_column, "control_group": control_group,
                "treatment_group": treatment_group, "blocking_column": blocking_column.strip() or None if blocking_column is not None else None,
                "organism": organism,
            },
            enable_enrichment=enable_enrichment,
        )
        run = ResearchRun(request=payload.request, request_json=payload.model_dump_json(), status="pending")
        session.add(run)
        session.commit()
        session.refresh(run)
        background_tasks.add_task(_process_run, run.id)
        return _run_response(run, session)
    except Exception:
        shutil.rmtree(upload_dir, ignore_errors=True)
        raise
    finally:
        await counts_file.close()
        await metadata_file.close()


def _process_run(run_id: str, resume: dict | None = None, continue_existing: bool = False) -> None:
    with SessionLocal() as session:
        try:
            run = get_run(session, run_id)
            if not run:
                return
            run.status = "running"
            session.commit()
            payload = ResearchRequest.model_validate_json(run.request_json)
            result = execute_research_workflow(
                payload, session, checkpointer=app.state.checkpointer, thread_id=run_id, resume=resume,
                continue_existing=continue_existing,
            )
            run = get_run(session, run_id)
            if result.get("__interrupt__"):
                interrupt = result["__interrupt__"][0].value
                result_trace = result.get("trace", []) + [{"node": "human_approval", "status": "requested", **interrupt}]
                run.status = "needs_approval"
                run.plan_json = json.dumps(result.get("plan"), ensure_ascii=False)
                run.trace_json = json.dumps(result_trace, ensure_ascii=False)
            else:
                run.plan_json = json.dumps(result["plan"], ensure_ascii=False)
                run.trace_json = json.dumps(result["trace"], ensure_ascii=False)
                run.status = result["status"]
                run.completed_at = datetime.now(timezone.utc)
            session.commit()
        except Exception:
            session.rollback()
            failed_run = session.get(ResearchRun, run_id)
            if failed_run:
                failed_run.status = "failed"
                session.commit()
            logger.exception("Research run failed", extra={"run_id": run_id})


def _run_response(run: ResearchRun, session: Session) -> RunResponse:
    trace = json.loads(run.trace_json)
    literature_search_id = next((item.get("search_id") for item in trace if item.get("node") == "literature_search" and item.get("search_id")), None)
    literature = get_persisted_search(session, literature_search_id) if literature_search_id else None
    analysis = next((item.get("result") for item in trace if item.get("node") == "differential_expression" and item.get("result")), None)
    report_item = next((item.get("result") for item in trace if item.get("node") == "research_report" and item.get("result")), None)
    report = report_item.get("sections") if report_item else None
    return RunResponse(
        run_id=run.id,
        status=run.status,
        plan=ResearchPlan.model_validate(json.loads(run.plan_json)) if run.plan_json and json.loads(run.plan_json) else None,
        execution_trace=trace,
        literature=literature.model_dump(mode="json") if literature else None,
        analysis=analysis,
        report=report,
    )

@app.get("/runs/{run_id}", response_model=RunResponse)
def read_research_run(run_id: str, session: Session = Depends(get_db)):
    run = get_run(session, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Research run not found")
    return _run_response(run, session)


@app.get("/runs/{run_id}/artifacts/{artifact_name}", include_in_schema=False)
def read_run_artifact(run_id: str, artifact_name: str, session: Session = Depends(get_db)):
    run = get_run(session, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Research run not found")
    analysis = next((item.get("result") for item in json.loads(run.trace_json) if item.get("node") == "differential_expression" and item.get("result")), None)
    if not analysis:
        raise HTTPException(status_code=404, detail="Analysis artifact not found")
    allowed_paths = set(analysis.get("plots", {}).values()) | {analysis.get("differential_expression_file")}
    artifact = next((Path(value) for value in allowed_paths if value and Path(value).name == artifact_name), None)
    if artifact is None:
        raise HTTPException(status_code=404, detail="Analysis artifact not found")
    artifact = artifact.resolve()
    try:
        artifact.relative_to(RESULTS_ROOT)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Analysis artifact not found") from exc
    if not artifact.is_file():
        raise HTTPException(status_code=404, detail="Analysis artifact not found")
    return FileResponse(artifact)


@app.get("/runs/{run_id}/report.md", response_class=PlainTextResponse)
def download_run_report(run_id: str, session: Session = Depends(get_db)):
    run = get_run(session, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Research run not found")
    trace = json.loads(run.trace_json)
    report_item = next((item.get("result") for item in trace if item.get("node") == "research_report" and item.get("result")), None)
    if not report_item:
        raise HTTPException(status_code=409, detail="Research report is not available until the workflow finishes")
    markdown = report_item.get("report_markdown")
    if not markdown:
        raise HTTPException(status_code=500, detail="Stored research report is invalid")
    markdown = f"{markdown}\nRun ID: `{run_id}`\n"
    return PlainTextResponse(markdown, headers={"Content-Disposition": f'attachment; filename="bioresearch-report-{run_id}.md"'})


@app.post("/runs/{run_id}/approval", response_model=RunResponse, status_code=202)
def approve_research_run(run_id: str, payload: RunApproval, background_tasks: BackgroundTasks, session: Session = Depends(get_db)):
    run = get_run(session, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Research run not found")
    if run.status != "needs_approval":
        raise HTTPException(status_code=409, detail=f"Run is not awaiting approval (status={run.status})")
    if payload.approved:
        background_tasks.add_task(_process_run, run_id, {"approved": True, "comment": payload.comment})
    else:
        background_tasks.add_task(_process_run, run_id, {"approved": False, "comment": payload.comment})
    run.status = "running"
    session.commit()
    return _run_response(run, session)


@app.post("/runs/{run_id}/resume", response_model=RunResponse, status_code=202)
def resume_interrupted_run(run_id: str, background_tasks: BackgroundTasks, session: Session = Depends(get_db)):
    run = get_run(session, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Research run not found")
    if run.status not in {"interrupted", "failed"}:
        raise HTTPException(status_code=409, detail=f"Run cannot be resumed (status={run.status})")
    background_tasks.add_task(_process_run, run_id, None, True)
    run.status = "running"
    session.commit()
    return _run_response(run, session)


@app.post("/literature/search", response_model=PubMedSearchResponse)
def create_literature_search(payload: PubMedSearchRequest, session: Session = Depends(get_db)):
    try:
        return search_and_persist(session, payload)
    except PubMedError as exc:
        logger.warning("PubMed search failed", extra={"search_id": exc.search_id, "error_category": exc.code})
        raise HTTPException(status_code=502, detail={"code": exc.code, "message": str(exc), "search_id": exc.search_id}) from exc


@app.get("/literature/searches/{search_id}", response_model=PubMedSearchResponse)
def read_literature_search(search_id: str, session: Session = Depends(get_db)):
    result = get_persisted_search(session, search_id)
    if not result:
        raise HTTPException(status_code=404, detail="Literature search not found")
    return result
