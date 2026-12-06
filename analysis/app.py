import hashlib
import os
from pathlib import Path
from uuid import UUID

from fastapi import HTTPException, Request
from starlette.concurrency import run_in_threadpool

from analysis.checker import analyze
from common.database import Database
from common.http import ServiceError, call, create_app, validated_body
from common.models import AnalysisRequest, Artifact, Report, now

db = Database(Path(os.getenv("DATA_DIR", "data/analysis")) / "analysis.sqlite3")
STORE_URL = os.getenv("STORE_URL", "http://127.0.0.1:8001")
app = create_app("ВышBuild · File Analysis Service")


@app.post("/reports", response_model=Report, tags=["Отчёты"])
async def build(payload: AnalysisRequest, request: Request):
    existing = db.get(str(payload.submission_id))
    if existing:
        if any(existing[key] != value for key, value in payload.model_dump(mode="json").items()):
            raise HTTPException(409, "Для этой сдачи уже сохранён отчёт с другими метаданными.")
        return existing
    client = request.app.state.http
    metadata = await call(client, "store", "GET", f"{STORE_URL}/artifacts/{payload.artifact_id}")
    artifact = validated_body(metadata, "store", Artifact)
    response = await call(client, "store", "GET", f"{STORE_URL}/artifacts/{payload.artifact_id}/content")
    if len(response.content) != artifact.size or hashlib.sha256(response.content).hexdigest() != artifact.sha256:
        raise ServiceError("store", "Контрольная сумма артефакта не совпала.", 502)
    checks = await run_in_threadpool(analyze, response.content, artifact.filename)
    success = all(item.success for item in checks)
    report = Report(
        **payload.model_dump(),
        id=payload.submission_id,
        success=success,
        status="passed" if success else "failed",
        checks=checks,
        created_at=now(),
    )
    # Повторный вызов после потери HTTP-ответа не создаёт дубликатов отчёта.
    return db.put(report.model_dump(mode="json"), immutable=True)


@app.get("/reports/{report_id}", response_model=Report, tags=["Отчёты"])
def report(report_id: UUID):
    result = db.get(str(report_id))
    if result is None:
        raise HTTPException(404, "Отчёт не найден.")
    return result


@app.get("/assignments/{assignment_id}/reports", response_model=list[Report], tags=["Отчёты"])
def assignment_reports(assignment_id: str):
    return db.for_assignment(assignment_id)
