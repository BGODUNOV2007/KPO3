from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import httpx

from common.http import MAX_UPLOAD


def upload(client, assignment="ДЗ-3", content=b"print('ok')", filename="main.py", student="Иван Иванов"):
    return client.post(
        "/submissions",
        data={"student": student, "assignment_id": assignment},
        files={"file": (filename, content, "application/octet-stream")},
    )


def test_full_flow_and_persistence(client, cluster):
    assignment = str(uuid4())
    response = upload(client, assignment)
    assert response.status_code == 201, response.text
    result = response.json()
    submission, report = result["submission"], result["report"]
    assert submission["status"] == "completed"
    assert report["success"] is True
    assert client.get(f"/submissions/{submission['id']}").json() == submission
    assert client.get(f"/reports/{report['id']}").json() == report
    assert client.get(f"/artifacts/{submission['artifact_id']}/content").content == b"print('ok')"
    assert "Журнал проверки" in client.get(f"/ui/reports/{report['id']}").text
    for service in ("store", "analysis", "gateway"):
        cluster.stop(service)
        cluster.start(service)
    assert client.get(f"/reports/{report['id']}").json() == report
    assert client.get(f"/submissions/{submission['id']}").json() == submission
    assert client.get(f"/artifacts/{submission['artifact_id']}/content").content == b"print('ok')"


def test_red_report_summary_and_attempts(client):
    assignment = str(uuid4())
    assert upload(client, assignment).json()["report"]["success"]
    red = upload(client, assignment, b"def wrong(:")
    assert red.status_code == 201
    assert red.json()["report"]["success"] is False
    assert upload(client, assignment, b"").json()["report"]["success"] is False
    summary = client.get(f"/assignments/{assignment}/reports").json()["summary"]
    assert summary == {"total": 3, "passed": 1, "failed": 2, "without_report": 0}


def test_analysis_outage_and_retry(client, cluster):
    assignment = str(uuid4())
    cluster.stop("analysis")
    try:
        response = upload(client, assignment)
        assert response.status_code == 503
        error = response.json()["error"]
        assert error["artifact_id"]
        assert client.get(f"/submissions/{error['submission_id']}").json()["status"] == "analysis_failed"
        assert client.get(f"/artifacts/{error['artifact_id']}/content").status_code == 200
        assert client.get(f"/assignments/{assignment}/reports").status_code == 503
        assert client.get("/ready").status_code == 503
        assert client.get("/", params={"assignment_id": assignment}).status_code == 200
    finally:
        cluster.start("analysis")
    first = client.post(error["retry_url"])
    assert first.status_code == 200
    assert first.json()["report"]["success"]
    second = client.post(error["retry_url"])
    assert second.json()["report"] == first.json()["report"]
    assert len(client.get(f"/assignments/{assignment}/reports").json()["reports"]) == 1


def test_store_outage(client, cluster):
    cluster.stop("store")
    try:
        response = upload(client)
        assert response.status_code == 503
        error = response.json()["error"]
        assert error["service"] == "store"
        assert error["artifact_id"] is None
        assert client.get(f"/submissions/{error['submission_id']}").json()["status"] == "store_failed"
        assert client.post(f"/submissions/{error['submission_id']}/retry").status_code == 409
    finally:
        cluster.start("store")


def test_validation_and_limits(client):
    assert upload(client, student="   ").status_code == 422
    assert upload(client, assignment="folder/task").status_code == 422
    assert client.post("/submissions", data={"student": "test"}).status_code == 422
    assert client.get("/submissions/not-a-uuid").status_code == 422
    assert client.get(f"/submissions/{uuid4()}").status_code == 404
    assert client.get(f"/reports/{uuid4()}").status_code == 404
    assert client.get(f"/artifacts/{uuid4()}/content").status_code == 404
    assert upload(client, content=b"x" * (MAX_UPLOAD + 1)).status_code == 413
    assert upload(client, content=b"x" * (MAX_UPLOAD + 2 * 1024 * 1024)).status_code == 413


def test_parallel_submissions(client):
    assignment = str(uuid4())
    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(lambda _: upload(client, assignment), range(8)))
    assert all(result.status_code == 201 for result in results)
    assert len({result.json()["submission"]["id"] for result in results}) == 8
    assert client.get(f"/assignments/{assignment}/reports").json()["summary"]["passed"] == 8


def test_openapi_and_html_escaping(client, cluster):
    for service in ("store", "analysis", "gateway"):
        response = httpx.get(cluster.url(service) + "/openapi.json", trust_env=False)
        assert response.status_code == 200
        assert response.json()["paths"]
    assignment = str(uuid4())
    result = upload(client, assignment, student="<script>alert(1)</script>").json()
    html = client.get(f"/ui/reports/{result['report']['id']}").text
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html
    assert "Сводка преподавателя" in client.get("/").text


def test_analysis_idempotency_conflict(client, cluster):
    result = upload(client).json()
    payload = {key: result["report"][key] for key in ("submission_id", "artifact_id", "student", "assignment_id")}
    response = httpx.post(cluster.url("analysis") + "/reports", json=payload, trust_env=False)
    assert response.json() == result["report"]
    payload["student"] = "Другой студент"
    assert httpx.post(cluster.url("analysis") + "/reports", json=payload, trust_env=False).status_code == 409
