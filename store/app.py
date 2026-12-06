import hashlib
import os
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import HTTPException, UploadFile
from fastapi.responses import FileResponse

from common.database import Database
from common.http import create_app, read_upload
from common.models import Artifact, now

DATA = Path(os.getenv("DATA_DIR", "data/store"))
FILES = DATA / "artifacts"
FILES.mkdir(parents=True, exist_ok=True)
db = Database(DATA / "store.sqlite3")
app = create_app("ВышBuild · File Storing Service")


@app.post("/artifacts", response_model=Artifact, status_code=201, tags=["Артефакты"])
async def upload(file: UploadFile):
    data = await read_upload(file)
    identifier = str(uuid4())
    filename = (file.filename or "source").replace("\\", "/").split("/")[-1][:200]
    artifact = Artifact(
        id=identifier, filename=filename, size=len(data), sha256=hashlib.sha256(data).hexdigest(), created_at=now()
    )
    temporary = FILES / (identifier + ".tmp")
    target = FILES / identifier
    try:
        temporary.write_bytes(data)
        temporary.replace(target)
        db.put(artifact.model_dump(mode="json"), immutable=True)
    except Exception:
        temporary.unlink(missing_ok=True)
        target.unlink(missing_ok=True)
        raise
    return artifact


@app.get("/artifacts/{artifact_id}", response_model=Artifact, tags=["Артефакты"])
def metadata(artifact_id: UUID):
    artifact = db.get(str(artifact_id))
    if artifact is None:
        raise HTTPException(404, "Артефакт не найден.")
    return artifact


@app.get("/artifacts/{artifact_id}/content", response_class=FileResponse, tags=["Артефакты"])
def content(artifact_id: UUID):
    artifact = metadata(artifact_id)
    path = FILES / str(artifact_id)
    if not path.is_file():
        raise HTTPException(404, "Файл артефакта отсутствует.")
    return FileResponse(path, filename=artifact["filename"], media_type="application/octet-stream")
