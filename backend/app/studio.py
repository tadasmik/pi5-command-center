"""Dev Studio projects under ~/dev-studio. No host execution of project code."""

from __future__ import annotations

import ast
import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from fastapi import HTTPException

from app.config import data_dir, demo_mode_enabled
from app.db import active_db_path, connect, secure_sqlite, utc_now_iso
from app.validate import require_slug

DOCKER_IMAGE = "python:3.12-alpine"
QA_PYTHON = """
import ast, pathlib, sys
root = pathlib.Path("/work")
failed = False
spec = root / "spec.md"
if not spec.is_file() or spec.stat().st_size == 0:
    print("FAIL spec.md missing or empty")
    failed = True
else:
    print("OK spec.md present")
for path in sorted(root.rglob("*.py")):
    if any(part.startswith(".") or part == ".git" for part in path.relative_to(root).parts):
        continue
    try:
        ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError) as exc:
        print(f"FAIL {path.relative_to(root)} {exc.__class__.__name__}")
        failed = True
    else:
        print(f"OK {path.relative_to(root)}")
sys.exit(1 if failed else 0)
"""


def studio_root() -> Path:
    if demo_mode_enabled():
        root = data_dir() / "demo-studio"
    else:
        override = os.environ.get("PI5_DEV_STUDIO")
        root = Path(override) if override else Path.home() / "dev-studio"
    root.mkdir(parents=True, exist_ok=True)
    return root.resolve()


def project_dir(slug: str) -> Path:
    checked = require_slug(slug)
    root = studio_root()
    path = (root / checked).resolve()
    try:
        path.relative_to(root)
    except ValueError:
        raise HTTPException(status_code=400, detail="invalid slug") from None
    if path == root:
        raise HTTPException(status_code=400, detail="invalid slug")
    return path


def docker_setup_commands() -> list[str]:
    commands: list[str] = []
    if shutil.which("docker") is None:
        commands.extend(
            [
                "sudo apt-get update",
                "sudo apt-get install -y docker.io",
                "sudo systemctl enable --now docker",
            ]
        )
    commands.append("sudo usermod -aG docker openclaw-pi")
    commands.append("log out and back in, then: systemctl --user restart pi5-command-center.service")
    return commands


def docker_available() -> bool:
    if shutil.which("docker") is None:
        return False
    try:
        proc = subprocess.run(
            ["docker", "info"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
            shell=False,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return proc.returncode == 0


def docker_image_present(image: str = DOCKER_IMAGE) -> bool:
    try:
        proc = subprocess.run(
            ["docker", "image", "inspect", image],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
            shell=False,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return proc.returncode == 0


def docker_argv(project: Path) -> list[str]:
    mounted = project.resolve()
    root = studio_root()
    mounted.relative_to(root)
    return [
        "docker",
        "run",
        "--rm",
        "--network",
        "none",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--pids-limit",
        "64",
        "--memory",
        "256m",
        "--cpus",
        "0.5",
        "--user",
        "65534:65534",
        "--security-opt",
        "no-new-privileges",
        "-v",
        f"{mounted}:/work:ro",
        DOCKER_IMAGE,
        "python",
        "-c",
        QA_PYTHON,
    ]


def run_command(argv: list[str], timeout: int = 15) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=timeout,
            shell=False,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return 124, "qa timed out\n"
    except OSError:
        return 127, "qa command could not start\n"
    output = proc.stdout or ""
    if proc.stderr:
        output = f"{output}\n{proc.stderr}" if output else proc.stderr
    return proc.returncode, output[-4000:]


def static_qa(project: Path) -> tuple[int, str]:
    lines = ["sandbox=static (project code was not executed)"]
    failed = False
    spec = project / "spec.md"
    if not spec.is_file() or spec.stat().st_size == 0:
        lines.append("FAIL spec.md missing or empty")
        failed = True
    else:
        lines.append("OK spec.md present")
    root = project.resolve()
    for path in sorted(project.rglob("*.py")):
        if any(part.startswith(".") or part == ".git" for part in path.relative_to(project).parts):
            continue
        if path.is_symlink():
            try:
                path.resolve().relative_to(root)
            except ValueError:
                lines.append(f"FAIL symlink escapes project {path.relative_to(project)}")
                failed = True
                continue
        try:
            ast.parse(path.read_text(encoding="utf-8"))
        except (OSError, SyntaxError, UnicodeError):
            lines.append(f"FAIL {path.relative_to(project)}")
            failed = True
        else:
            lines.append(f"OK {path.relative_to(project)}")
    for path in project.rglob("*"):
        if not path.is_symlink():
            continue
        try:
            path.resolve().relative_to(root)
        except ValueError:
            lines.append(f"FAIL symlink escapes project {path.relative_to(project)}")
            failed = True
    return (1 if failed else 0), "\n".join(lines) + "\n"


def _upsert(slug: str, name: str, repo: Path, status: str) -> None:
    path = active_db_path()
    conn = connect(path)
    try:
        now = utc_now_iso()
        row = conn.execute("SELECT id FROM dev_projects WHERE slug = ?", (slug,)).fetchone()
        if row is None:
            conn.execute(
                """
                INSERT INTO dev_projects (slug, name, repo_path, status, preview_port, updated_at)
                VALUES (?, ?, ?, ?, NULL, ?)
                """,
                (slug, name, str(repo), status, now),
            )
        else:
            conn.execute(
                """
                UPDATE dev_projects
                SET name = ?, repo_path = ?, status = ?, updated_at = ?
                WHERE slug = ?
                """,
                (name, str(repo), status, now, slug),
            )
        conn.commit()
    finally:
        conn.close()
        secure_sqlite(path)


def _row(slug: str) -> dict[str, object] | None:
    conn = connect(active_db_path())
    try:
        row = conn.execute(
            "SELECT slug, name, status, updated_at FROM dev_projects WHERE slug = ?",
            (slug,),
        ).fetchone()
    finally:
        conn.close()
    return None if row is None else dict(row)


def _location() -> str:
    return "demo-studio" if demo_mode_enabled() else "dev-studio"


def _read_spec(project: Path) -> str:
    spec = project / "spec.md"
    if not spec.is_file():
        return ""
    return spec.read_text(encoding="utf-8")[:200_000]


def _project_payload(slug: str, name: str, status: str, updated_at: str, project: Path) -> dict[str, object]:
    return {
        "slug": slug,
        "name": name,
        "status": status,
        "updated_at": updated_at,
        "location": _location(),
        "demo_mode": demo_mode_enabled(),
        "spec": _read_spec(project),
    }


def ensure_demo_project() -> None:
    if not demo_mode_enabled():
        return
    project = project_dir("demo-sensor")
    if project.exists() and (project / "spec.md").is_file():
        return
    project.mkdir(parents=True, exist_ok=True)
    os.chmod(project, 0o700)
    spec = project / "spec.md"
    spec.write_text(
        "# demo-sensor\n\nSynthetic Dev Studio project for DEMO MODE screenshots.\n\n## Goal\n\nShow a spec, a file list, and a static QA pass without touching the live dev-studio tree.\n",
        encoding="utf-8",
    )
    os.chmod(spec, 0o600)
    notes = project / "notes.txt"
    notes.write_text("Synthetic note. Not a live repository.\n", encoding="utf-8")
    os.chmod(notes, 0o600)
    _upsert("demo-sensor", "Demo sensor", project, "demo")


def list_projects() -> dict[str, object]:
    if demo_mode_enabled():
        ensure_demo_project()
    root = studio_root()
    projects = []
    for path in sorted(root.iterdir()):
        if not path.is_dir() or path.is_symlink():
            continue
        try:
            require_slug(path.name)
        except HTTPException:
            continue
        row = _row(path.name)
        name = str(row["name"]) if row else path.name
        status = str(row["status"]) if row else "new"
        updated = str(row["updated_at"]) if row else utc_now_iso()
        projects.append(
            {
                "slug": path.name,
                "name": name,
                "status": status,
                "updated_at": updated,
                "location": _location(),
            }
        )
    return {"demo_mode": demo_mode_enabled(), "location": _location(), "projects": projects}


def create_project(slug: str, name: str | None) -> tuple[int, dict[str, object]]:
    if demo_mode_enabled():
        ensure_demo_project()
    checked = require_slug(slug)
    label = (name or checked).strip() or checked
    if len(label) > 80 or any(ord(char) < 32 for char in label):
        raise HTTPException(status_code=400, detail="invalid name")
    project = project_dir(checked)
    created = not project.exists()
    project.mkdir(parents=True, exist_ok=True)
    os.chmod(project, 0o700)
    spec = project / "spec.md"
    if not spec.exists():
        spec.write_text(f"# {label}\n\n## Goal\n\n## QA notes\n", encoding="utf-8")
        os.chmod(spec, 0o600)
    status = "demo" if demo_mode_enabled() else "new"
    _upsert(checked, label, project, status)
    row = _row(checked)
    payload = _project_payload(
        checked,
        str(row["name"]) if row else label,
        str(row["status"]) if row else status,
        str(row["updated_at"]) if row else utc_now_iso(),
        project,
    )
    return (201 if created else 200), payload


def get_project(slug: str) -> dict[str, object]:
    if demo_mode_enabled():
        ensure_demo_project()
    project = project_dir(slug)
    if not project.is_dir():
        raise HTTPException(status_code=404, detail="project not found")
    row = _row(slug)
    return _project_payload(
        slug,
        str(row["name"]) if row else slug,
        str(row["status"]) if row else "new",
        str(row["updated_at"]) if row else utc_now_iso(),
        project,
    )


def list_files(slug: str) -> dict[str, object]:
    if demo_mode_enabled():
        ensure_demo_project()
    project = project_dir(slug)
    if not project.is_dir():
        raise HTTPException(status_code=404, detail="project not found")
    root = project.resolve()
    files: list[dict[str, object]] = []
    for dirpath, dirnames, filenames in os.walk(project, followlinks=False):
        dirnames[:] = [name for name in dirnames if name != ".git" and not name.startswith(".")]
        for filename in sorted(filenames):
            if filename.startswith("."):
                continue
            path = Path(dirpath) / filename
            relative = path.relative_to(project).as_posix()
            if path.is_symlink():
                try:
                    path.resolve().relative_to(root)
                    kind = "symlink"
                except ValueError:
                    kind = "symlink-escape"
                files.append({"path": relative, "size": 0, "kind": kind})
            elif path.is_file():
                files.append({"path": relative, "size": path.stat().st_size, "kind": "file"})
            if len(files) >= 200:
                break
        if len(files) >= 200:
            break
    return {"slug": slug, "demo_mode": demo_mode_enabled(), "files": files}


def write_spec(slug: str, content: str) -> dict[str, object]:
    if len(content) > 200_000 or "\x00" in content:
        raise HTTPException(status_code=400, detail="invalid spec")
    if demo_mode_enabled():
        ensure_demo_project()
    project = project_dir(slug)
    if not project.is_dir():
        raise HTTPException(status_code=404, detail="project not found")
    spec = project / "spec.md"
    spec.write_text(content, encoding="utf-8")
    os.chmod(spec, 0o600)
    row = _row(slug)
    name = str(row["name"]) if row else slug
    status = str(row["status"]) if row else "new"
    _upsert(slug, name, project, status)
    return get_project(slug)


def run_qa(slug: str) -> dict[str, object]:
    if demo_mode_enabled():
        ensure_demo_project()
    project = project_dir(slug)
    if not project.is_dir():
        raise HTTPException(status_code=404, detail="project not found")
    if demo_mode_enabled():
        output = "sandbox=demo\nOK spec.md present\nDEMO MODE static QA. Project code was not executed.\n"
        _upsert(slug, str((_row(slug) or {}).get("name") or slug), project, "demo-qa")
        return {
            "slug": slug,
            "sandbox": "demo",
            "docker_available": False,
            "exit_code": 0,
            "output": output,
            "setup": [],
            "demo_mode": True,
        }
    if docker_available() and docker_image_present():
        code, output = run_command(docker_argv(project))
        sandbox = "docker"
        setup: list[str] = []
    else:
        code, output = static_qa(project)
        sandbox = "static"
        setup = docker_setup_commands()
        if docker_available() and not docker_image_present():
            output += f"Docker is reachable, but {DOCKER_IMAGE} is not local. QA did not pull images or execute project code.\n"
            setup = [f"docker pull {DOCKER_IMAGE}"]
    status = "qa-ok" if code == 0 else "qa-failed"
    row = _row(slug)
    _upsert(slug, str(row["name"]) if row else slug, project, status)
    return {
        "slug": slug,
        "sandbox": sandbox,
        "docker_available": docker_available(),
        "exit_code": code,
        "output": output,
        "setup": setup,
        "demo_mode": False,
        "checked_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
