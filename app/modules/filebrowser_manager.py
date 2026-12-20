import json
import os
import re
from datetime import datetime
import mimetypes
from pathlib import Path
from urllib.parse import quote

import httpx
from dotenv import load_dotenv
from fastapi import APIRouter, Body, HTTPException, Query, Request
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel

load_dotenv(Path(__file__).resolve().parent.parent / "env" / ".env")

router = APIRouter(prefix="/filebrowser", tags=["File Browser"])

FB_URL = os.getenv("FILEBROWSER_URL", "").rstrip("/")
FB_USER = os.getenv("FILEBROWSER_USER", "")
FB_PASS = os.getenv("FILEBROWSER_PASS", "")
FB_SOURCE = os.getenv("FILEBROWSER_SOURCE", "drive")  # FileBrowser Quantum source 이름
# 자체 서명 인증서 환경 기본값: 검증 끔. 정식 인증서면 FILEBROWSER_VERIFY_TLS=true
FB_VERIFY = os.getenv("FILEBROWSER_VERIFY_TLS", "false").lower() == "true"

_client = httpx.AsyncClient(verify=FB_VERIFY, timeout=httpx.Timeout(30.0, read=None))
_token: str | None = None


async def _login() -> str:
    global _token
    if not (FB_URL and FB_USER and FB_PASS):
        raise HTTPException(503, "FILEBROWSER_URL/USER/PASS 환경변수가 설정되지 않았습니다.")
    try:
        r = await _client.post(f"{FB_URL}/api/auth/login", params={"username": FB_USER}, headers={"X-Password": FB_PASS})
    except httpx.HTTPError as e:
        raise HTTPException(502, f"File Browser 연결 실패: {e}")
    if r.status_code != 200:
        raise HTTPException(502, f"File Browser 로그인 실패: {r.status_code}")
    _token = r.text.strip().strip('"')
    return _token


async def _send(method: str, api_path: str, params=None, *, headers=None, content=None, stream=False):
    """토큰 자동 로그인/401 시 1회 재로그인. 업로드 스트림은 재시도 불가라 401이면 그대로 실패."""
    for attempt in (0, 1):
        token = _token or await _login()
        req = _client.build_request(
            method, f"{FB_URL}{api_path}", params={"source": FB_SOURCE, **(params or {})}, content=content,
            headers={**(headers or {}), "Authorization": f"Bearer {token}"},
        )
        try:
            r = await _client.send(req, stream=stream)
        except httpx.HTTPError as e:
            raise HTTPException(502, f"File Browser 연결 실패: {e}")
        if r.status_code != 401 or attempt == 1 or content is not None:
            return r
        await r.aclose()
        await _login()


def _msg(r, default: str) -> str:
    try:
        return r.json()["message"]
    except Exception:
        return r.text or default


_TS_RE = re.compile(r"(?<!\d)((?:19|20)\d{2})[-_.]?(0[1-9]|1[0-2])[-_.]?(0[1-9]|[12]\d|3[01])(?:[ _T.-]?([01]\d|2[0-3])[.:_-]?([0-5]\d)[.:_-]?([0-5]\d))?(?!\d)")


def _taken_at(name: str, modified: str | None) -> str | None:
    """촬영 시각: 파일명(20261203_174445, 2026-12-03 17.44.45 등)에서 추출, 없으면 수정시각.
    ponytail: mp4/EXIF 내부 메타데이터는 읽지 않음. 파일명 규칙이 없는 파일은 수정시각 사용."""
    m = _TS_RE.search(name)
    if m:
        y, mo, d, h, mi, se = (int(x) if x else 0 for x in m.groups())
        try:
            return datetime(y, mo, d, h, mi, se).isoformat()
        except ValueError:
            pass
    return modified


def _norm(path: str) -> str:
    p = "/" + path.strip("/")
    if ".." in p.split("/"):
        raise HTTPException(400, "잘못된 경로")
    return p


@router.get("/files")
async def list_files(path: str = Query(default="/")):
    p = _norm(path)
    r = await _send("GET", "/api/resources", {"path": p})
    if r.status_code != 200:
        raise HTTPException(r.status_code, _msg(r, "목록 조회 실패"))
    data = r.json()
    items = [
        {
            "id": f"{p.rstrip('/')}/{it['name']}",
            "name": it["name"],
            "isFolder": it["type"] == "directory",
            "size": None if it["type"] == "directory" else it.get("size"),
            "modifiedTime": it.get("modified"),
            "mimeType": "folder" if it["type"] == "directory" else (mimetypes.guess_type(it["name"])[0] or it["type"]),
            "hasPreview": bool(it.get("hasPreview")),
            "takenAt": None if it["type"] == "directory" else _taken_at(it["name"], it.get("modified")),
        }
        for it in (data.get("folders") or []) + (data.get("files") or [])
    ]
    items.sort(key=lambda i: (not i["isFolder"], i["name"].lower()))
    return {"path": p, "items": items}


@router.get("/content")
async def get_content(request: Request, path: str, download: bool = False):
    """Range 요청을 그대로 전달 → 비디오 탐색/스트리밍 가능."""
    p = _norm(path)
    fwd = {"Range": request.headers["Range"]} if "Range" in request.headers else None
    # inline=true를 붙이면 File Browser가 audio/video를 403으로 막는다. inline 처리는 아래 헤더로 직접 한다.
    r = await _send("GET", "/api/resources/download", {"file": p}, headers=fwd, stream=True)
    if r.status_code not in (200, 206):
        await r.aclose()
        raise HTTPException(r.status_code, "파일을 가져올 수 없습니다.")

    name = p.rsplit("/", 1)[-1]
    headers = {
        "Content-Disposition": f"{'attachment' if download else 'inline'}; filename*=UTF-8''{quote(name)}",
        "Accept-Ranges": "bytes",
    }
    for h in ("Content-Length", "Content-Range", "Content-Type", "Last-Modified"):
        if h in r.headers:
            headers[h] = r.headers[h]
    if "Content-Type" not in headers:
        headers["Content-Type"] = mimetypes.guess_type(name)[0] or "application/octet-stream"

    async def body():
        try:
            async for chunk in r.aiter_raw(1024 * 1024):
                yield chunk
        finally:
            await r.aclose()

    return StreamingResponse(body(), status_code=r.status_code, headers=headers)


@router.post("/upload")
async def upload(request: Request, path: str, override: bool = False):
    """요청 본문(raw bytes)을 File Browser로 그대로 스트리밍. path = 저장될 전체 경로(파일명 포함)."""
    p = _norm(path)
    if p == "/":
        raise HTTPException(400, "파일 경로가 필요합니다.")
    headers = {}
    if "content-length" in request.headers:
        headers["Content-Length"] = request.headers["content-length"]
    r = await _send(
        "POST", "/api/resources",
        {"path": p, "override": "true" if override else "false"},
        headers=headers, content=request.stream(),
    )
    if r.status_code == 409:
        raise HTTPException(409, "같은 이름의 파일이 이미 있습니다.")
    if r.status_code not in (200, 201):
        raise HTTPException(r.status_code, _msg(r, "업로드 실패"))
    return {"ok": True, "path": p}


@router.post("/mkdir")
async def mkdir(path: str):
    p = _norm(path)
    if p == "/":
        raise HTTPException(400, "폴더 이름이 필요합니다.")
    r = await _send("POST", "/api/resources", {"path": p, "isDir": "true"})
    if r.status_code == 409:
        raise HTTPException(409, "같은 이름이 이미 있습니다.")
    if r.status_code not in (200, 201):
        raise HTTPException(r.status_code, _msg(r, "폴더 생성 실패"))
    return {"ok": True, "path": p}


@router.delete("/files")
async def delete(path: str):
    """파일 또는 폴더(하위 포함) 삭제."""
    p = _norm(path)
    if p == "/":
        raise HTTPException(400, "루트는 삭제할 수 없습니다.")
    r = await _send("DELETE", "/api/resources", {"path": p})
    if r.status_code not in (200, 204):
        raise HTTPException(r.status_code, _msg(r, "삭제 실패"))
    return {"ok": True}


class MoveBody(BaseModel):
    items: list[str]
    dest: str  # 대상 폴더 경로
    action: str = "move"  # move | copy
    overwrite: bool = False


async def _patch(action: str, pairs: list[tuple[str, str]], overwrite: bool = False):
    body = {
        "action": action,
        "overwrite": overwrite,
        "items": [{"fromSource": FB_SOURCE, "fromPath": a, "toSource": FB_SOURCE, "toPath": b} for a, b in pairs],
    }
    r = await _send("PATCH", "/api/resources", headers={"Content-Type": "application/json"}, content=json.dumps(body).encode())
    if r.status_code not in (200, 204):
        raise HTTPException(r.status_code, _msg(r, "작업 실패"))
    try:
        failed = r.json().get("failed") or []
    except Exception:
        failed = []
    if failed:
        raise HTTPException(409, f"{len(failed)}개 실패: {failed[0].get('message', '')}")
    return {"ok": True}


@router.post("/move")
async def move(body: MoveBody):
    """여러 항목을 dest 폴더로 이동/복사."""
    if body.action not in ("move", "copy"):
        raise HTTPException(400, "action은 move 또는 copy")
    dest = _norm(body.dest).rstrip("/")
    pairs = []
    for it in body.items:
        src = _norm(it)
        if src == "/":
            raise HTTPException(400, "루트는 옮길 수 없습니다.")
        if dest == src or dest.startswith(src + "/"):
            raise HTTPException(400, "폴더를 자기 자신 안으로 옮길 수 없습니다.")
        pairs.append((src, f"{dest}/{src.rsplit('/', 1)[-1]}"))
    return await _patch(body.action, pairs, body.overwrite)


@router.post("/rename")
async def rename(path: str, name: str):
    src = _norm(path)
    if src == "/" or not name.strip() or "/" in name:
        raise HTTPException(400, "잘못된 이름")
    parent = src.rsplit("/", 1)[0]
    return await _patch("rename", [(src, f"{parent}/{name.strip()}")])


@router.get("/search")
async def search(q: str, path: str = "/"):
    p = _norm(path)
    r = await _send("GET", "/api/tools/search", {"query": q, "scope": f"{FB_SOURCE}:{p}"})
    if r.status_code != 200:
        raise HTTPException(r.status_code, _msg(r, "검색 실패"))
    items = []
    for it in r.json() or []:
        full = "/" + it["path"].strip("/")
        is_dir = it.get("type") == "directory"
        items.append({
            "id": full, "name": full.rsplit("/", 1)[-1], "dir": full.rsplit("/", 1)[0] or "/",
            "isFolder": is_dir, "size": None if is_dir else it.get("size"), "modifiedTime": it.get("modified"),
            "mimeType": "folder" if is_dir else (mimetypes.guess_type(full)[0] or it.get("type")),
            "hasPreview": bool(it.get("hasPreview")),
            "takenAt": None if is_dir else _taken_at(full.rsplit("/", 1)[-1], it.get("modified")),
        })
    return {"items": items}


@router.get("/zip")
async def zip_download(path: list[str] = Query(...)):
    """파일/폴더 여러 개를 zip으로 스트리밍."""
    paths = [_norm(x) for x in path]
    r = await _send("GET", "/api/resources/download", {"algo": "zip", "file": paths}, stream=True)
    if r.status_code != 200:
        await r.aclose()
        raise HTTPException(r.status_code, "압축 다운로드 실패")
    name = (paths[0].rsplit("/", 1)[-1] if len(paths) == 1 else "download") or "download"

    async def body():
        try:
            async for chunk in r.aiter_raw(1024 * 1024):
                yield chunk
        finally:
            await r.aclose()

    return StreamingResponse(
        body(), media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}.zip"},
    )


@router.get("/text")
async def read_text(path: str):
    p = _norm(path)
    r = await _send("GET", "/api/resources", {"path": p, "content": "true"})
    if r.status_code != 200:
        raise HTTPException(r.status_code, _msg(r, "읽기 실패"))
    return {"content": r.json().get("content", "")}


@router.put("/text")
async def write_text(path: str, content: str = Body(embed=True)):
    p = _norm(path)
    r = await _send("PUT", "/api/resources", {"path": p}, content=content.encode())
    if r.status_code not in (200, 201, 204):
        raise HTTPException(r.status_code, _msg(r, "저장 실패"))
    return {"ok": True}


@router.get("/thumb")
async def thumb(path: str, size: str = "small"):
    p = _norm(path)
    r = await _send("GET", "/api/resources/preview", {"path": p, "size": size})
    if r.status_code != 200:
        raise HTTPException(r.status_code, "썸네일 없음")
    return Response(r.content, media_type=r.headers.get("Content-Type", "image/jpeg"),
                    headers={"Cache-Control": "private, max-age=3600"})
