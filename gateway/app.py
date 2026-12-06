import os
from pathlib import Path
from typing import Annotated
from urllib.parse import quote
from uuid import UUID, uuid4

from fastapi import Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from common.database import Database
from common.http import ServiceError, call, create_app, read_upload, validated_body
from common.models import Artifact, AssignmentId, AssignmentReports, Name, Report, Submission, SubmissionResult, now
from gateway.views import home_page, report_page

db = Database(Path(os.getenv("DATA_DIR", "data/gateway")) / "gateway.sqlite3")
STORE_URL = os.getenv("STORE_URL", "http://127.0.0.1:8001")
ANALYSIS_URL = os.getenv("ANALYSIS_URL", "http://127.0.0.1:8002")
app = create_app("ВышBuild · API Gateway")
ERRORS = {
    503: {"description": "Бизнес-сервис недоступен; JSON содержит идентификатор сдачи."},
    504: {"description": "Истекло время ожидания бизнес-сервиса."},
    502: {"description": "Бизнес-сервис вернул ошибку."},
}


def get_submission(submission_id: UUID) -> dict:
    value = db.get(str(submission_id))
    if value is None:
        raise HTTPException(404, "Сдача не найдена.")
    return value


def save_error(submission: dict, exc: ServiceError, status: str):
    exc.detail.update(submission_id=submission["id"], artifact_id=submission["artifact_id"])
    if submission["artifact_id"]:
        exc.detail["retry_url"] = f"/submissions/{submission['id']}/retry"
    else:
        exc.detail["hint"] = "Загрузите файл заново после восстановления хранилища."
    submission.update(status=status, error=exc.detail)
    db.put(submission)


async def run_analysis(submission: dict, request: Request) -> dict:
    submission.update(status="analyzing", error=None)
    db.put(submission)
    try:
        response = await call(
            request.app.state.http,
            "analysis",
            "POST",
            f"{ANALYSIS_URL}/reports",
            json={
                "submission_id": submission["id"],
                "artifact_id": submission["artifact_id"],
                "student": submission["student"],
                "assignment_id": submission["assignment_id"],
            },
        )
        report = validated_body(response, "analysis", Report).model_dump(mode="json")
    except ServiceError as exc:
        save_error(submission, exc, "analysis_failed")
        raise
    submission.update(status="completed", report_id=report["id"], error=None)
    db.put(submission)
    return {"submission": submission, "report": report}


@app.post("/submissions", response_model=SubmissionResult, status_code=201, tags=["Сдачи"], responses=ERRORS)
async def submit(
    request: Request, student: Annotated[Name, Form()], assignment_id: Annotated[AssignmentId, Form()], file: UploadFile
):
    """Сохранить сдачу и дождаться анализа. Красный отчёт тоже возвращается с HTTP 201."""
    data = await read_upload(file)
    submission = Submission(
        id=uuid4(),
        student=student,
        assignment_id=assignment_id,
        filename=file.filename or "source",
        created_at=now(),
        status="storing",
    ).model_dump(mode="json")
    db.put(submission)
    try:
        response = await call(
            request.app.state.http,
            "store",
            "POST",
            f"{STORE_URL}/artifacts",
            files={"file": (submission["filename"], data, "application/octet-stream")},
        )
        artifact = validated_body(response, "store", Artifact)
    except ServiceError as exc:
        save_error(submission, exc, "store_failed")
        raise
    submission["artifact_id"] = str(artifact.id)
    return await run_analysis(submission, request)


@app.get("/submissions/{submission_id}", response_model=Submission, tags=["Сдачи"])
def submission(submission_id: UUID):
    return get_submission(submission_id)


@app.post("/submissions/{submission_id}/retry", response_model=SubmissionResult, tags=["Сдачи"], responses=ERRORS)
async def retry(submission_id: UUID, request: Request):
    """Повторить анализ сохранённого файла; отчёт уникален для сдачи."""
    value = get_submission(submission_id)
    if value["artifact_id"] is None:
        raise HTTPException(409, "Файл не сохранён. Отправьте сдачу заново с файлом.")
    return await run_analysis(value, request)


@app.get("/reports/{report_id}", response_model=Report, tags=["Отчёты"], responses=ERRORS)
async def report(report_id: UUID, request: Request):
    response = await call(request.app.state.http, "analysis", "GET", f"{ANALYSIS_URL}/reports/{report_id}")
    return validated_body(response, "analysis", Report)


@app.get("/assignments/{assignment_id}/reports", response_model=AssignmentReports, tags=["Отчёты"], responses=ERRORS)
async def reports(assignment_id: str, request: Request):
    response = await call(
        request.app.state.http, "analysis", "GET", f"{ANALYSIS_URL}/assignments/{quote(assignment_id, safe='')}/reports"
    )
    items = [item.model_dump(mode="json") for item in validated_body(response, "analysis", list[Report])]
    submissions = db.for_assignment(assignment_id)
    # Отчёт мог сохраниться, даже если Gateway не получил HTTP-ответ.
    report_ids = {item["submission_id"] for item in items}
    passed = sum(item["success"] for item in items)
    summary = {
        "total": len(submissions),
        "passed": passed,
        "failed": len(items) - passed,
        "without_report": sum(item["id"] not in report_ids for item in submissions),
    }
    return {"assignment_id": assignment_id, "summary": summary, "submissions": submissions, "reports": items}


@app.get("/artifacts/{artifact_id}/content", tags=["Артефакты"], responses=ERRORS, response_class=Response)
async def download(artifact_id: UUID, request: Request):
    response = await call(request.app.state.http, "store", "GET", f"{STORE_URL}/artifacts/{artifact_id}/content")
    return Response(
        content=response.content,
        media_type="application/octet-stream",
        headers={"Content-Disposition": response.headers.get("content-disposition", "attachment")},
    )


@app.get("/ready", tags=["Состояние"], responses=ERRORS)
async def ready(request: Request):
    for service, url in (("store", STORE_URL), ("analysis", ANALYSIS_URL)):
        await call(request.app.state.http, service, "GET", url + "/health")
    return {"status": "ready"}


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
async def home(request: Request, assignment_id: str = ""):
    data, error = None, None
    if assignment_id:
        try:
            data = await reports(assignment_id, request)
        except ServiceError as exc:
            error = exc.detail["message"]
    return home_page(assignment_id, data, error)


@app.get("/ui/reports/{report_id}", response_class=HTMLResponse, include_in_schema=False)
async def report_view(report_id: UUID, request: Request):
    return report_page((await report(report_id, request)).model_dump(mode="json"))


@app.post("/ui/submissions", include_in_schema=False)
async def submit_form(
    request: Request, student: Annotated[Name, Form()], assignment_id: Annotated[AssignmentId, Form()], file: UploadFile
):
    try:
        result = await submit(request, student, assignment_id, file)
    except ServiceError as exc:
        text = f"{exc.detail['message']} Сдача: {exc.detail.get('submission_id', '—')}."
        return HTMLResponse(home_page(assignment_id, None, text), status_code=exc.status)
    return RedirectResponse(f"/ui/reports/{result['report']['id']}", status_code=303)
