"""Tab 3: Dev Studio."""

from __future__ import annotations

from fastapi import APIRouter, File, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel

from app.config import demo_mode_enabled
from app.dropzone import MAX_UPLOAD_BYTES, parse_upload
from app.redact import redact_text
from app.studio import create_project, get_project, list_files, list_projects, run_qa, write_spec
from app.validate import require_slug

router = APIRouter()

SAMPLE_NMAP = """<?xml version="1.0"?>
<nmaprun scanner="nmap">
  <host>
    <status state="up"/>
    <address addr="192.0.2.10" addrtype="ipv4"/>
    <ports>
      <port protocol="tcp" portid="22">
        <state state="open"/>
        <service name="ssh" product="OpenSSH"/>
      </port>
      <port protocol="tcp" portid="8080">
        <state state="open"/>
        <service name="http" product="demo"/>
      </port>
    </ports>
  </host>
</nmaprun>
"""

SAMPLE_WAZUH = """{
  "alerts": [
    {
      "timestamp": "2026-12-19T15:00:00Z",
      "rule": {"id": "5710", "level": 5, "description": "sshd authentication failed"},
      "agent": {"name": "pi5-demo"}
    }
  ]
}
"""


class ProjectIn(BaseModel):
    slug: str
    name: str | None = None


class SpecIn(BaseModel):
    content: str


class SampleIn(BaseModel):
    sample: str


def _privacy(payload: dict, redact: bool) -> dict:
    if not redact:
        return payload
    cleaned = dict(payload)
    markdown = cleaned.get("markdown")
    if isinstance(markdown, str):
        cleaned["markdown"] = redact_text(markdown)
    return cleaned


@router.get("/projects")
def projects() -> dict:
    return list_projects()


@router.post("/projects")
def add_project(body: ProjectIn, response: Response) -> dict:
    status, payload = create_project(body.slug, body.name)
    response.status_code = status
    return payload


@router.get("/projects/{slug}/files")
def project_files(slug: str) -> dict:
    require_slug(slug)
    return list_files(slug)


@router.put("/projects/{slug}/spec")
def put_spec(slug: str, body: SpecIn) -> dict:
    require_slug(slug)
    return write_spec(slug, body.content)


@router.post("/projects/{slug}/run-qa")
def project_qa(slug: str) -> dict:
    require_slug(slug)
    return run_qa(slug)


@router.get("/projects/{slug}")
def project_detail(slug: str) -> dict:
    require_slug(slug)
    return get_project(slug)


@router.get("/projects/{slug:path}")
def project_detail_reject(slug: str) -> dict:
    require_slug(slug)
    raise HTTPException(status_code=404, detail="project not found")


@router.post("/dropzone/parse")
async def dropzone_parse(
    file: UploadFile = File(...),
    redact: bool = Query(default=False),
) -> dict:
    payload = await file.read(MAX_UPLOAD_BYTES + 1)
    parsed = parse_upload(payload)
    parsed["demo_mode"] = demo_mode_enabled()
    return _privacy(parsed, redact)


@router.post("/dropzone/sample")
def dropzone_sample(body: SampleIn, redact: bool = Query(default=False)) -> dict:
    if not demo_mode_enabled():
        raise HTTPException(status_code=404, detail="samples are demo-only")
    if body.sample == "nmap":
        raw = SAMPLE_NMAP.encode("utf-8")
    elif body.sample == "wazuh":
        raw = SAMPLE_WAZUH.encode("utf-8")
    else:
        raise HTTPException(status_code=400, detail="unknown sample")
    parsed = parse_upload(raw)
    parsed["demo_mode"] = True
    return _privacy(parsed, redact)
