from datetime import datetime, timezone
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, StringConstraints

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
AssignmentId = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120, pattern=r"^[\w.-]+$")
]


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Artifact(BaseModel):
    id: UUID
    filename: str
    size: int
    sha256: str
    created_at: str


class AnalysisRequest(BaseModel):
    submission_id: UUID
    artifact_id: UUID
    student: Name
    assignment_id: AssignmentId


class Check(BaseModel):
    name: str
    success: bool
    message: str


class Report(AnalysisRequest):
    id: UUID
    status: Literal["passed", "failed"]
    success: bool
    checks: list[Check]
    created_at: str


class Submission(BaseModel):
    id: UUID
    student: Name
    assignment_id: AssignmentId
    filename: str
    created_at: str
    status: Literal["storing", "store_failed", "analyzing", "analysis_failed", "completed"]
    artifact_id: UUID | None = None
    report_id: UUID | None = None
    error: dict | None = None


class SubmissionResult(BaseModel):
    submission: Submission
    report: Report


class AssignmentReports(BaseModel):
    assignment_id: str
    summary: dict[str, int]
    submissions: list[Submission]
    reports: list[Report]
