"""Отдача файлов из materials/paas сервиса: список и скачивание без авторизации."""

import hashlib
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from starlette.responses import FileResponse

_PAAS_DIR_NAME = ("materials", "paas")


def paas_materials_dir() -> Path:
    """Каталог materials/paas от cwd процесса сервиса."""
    return Path.cwd().joinpath(*_PAAS_DIR_NAME)


def file_sha256(path: Path) -> str:
    """SHA-256 содержимого файла, hex в нижнем регистре."""
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def list_paas_files() -> list[dict]:
    """Относительные пути, размеры и sha256. Нет каталога — пустой список."""
    root = paas_materials_dir()
    if not root.is_dir():
        return []
    files = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        if _escapes(rel):
            continue
        files.append({"name": rel, "size": path.stat().st_size, "sha256": file_sha256(path)})
    files.sort(key=lambda item: item["name"])
    return files


def resolve_paas_file(rel: str) -> Path | None:
    """Файл внутри materials/paas. Выход из каталога и отсутствие файла — None."""
    root = paas_materials_dir()
    if not root.is_dir():
        return None
    rel = (rel or "").strip().replace("\\", "/")
    if _escapes(rel):
        return None
    root_resolved = root.resolve()
    target = (root_resolved / rel).resolve()
    if not target.is_relative_to(root_resolved) or not target.is_file():
        return None
    return target


def _escapes(rel: str) -> bool:
    if not rel or rel.startswith("/"):
        return True
    return any(part in ("", ".", "..") for part in rel.split("/"))


@bean
class PaasFastAPISupport:
    """GET /paas/files и GET /paas/files/{path} для каталога materials/paas."""

    def mount(self, fast_api: FastAPI) -> None:
        @fast_api.get("/paas/files")
        def paas_files():
            return JSONResponse({"files": list_paas_files()})

        @fast_api.get("/paas/files/{file_path:path}")
        def paas_file(file_path: str):
            path = resolve_paas_file(file_path)
            if path is None:
                raise HTTPException(status_code=404, detail="файл не найден")
            return FileResponse(path, filename=path.name)
