"""서재: obsidian-vault/1_독서기록 의 독후감(.md)을 폴더-노드 그래프로 보여주고 편집한다."""
import json
import os
import re
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Dict, Tuple

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from modules import notebook_manager as notebook

router = APIRouter(prefix="/library", tags=["Library"])

LIBRARY_FOLDER = "1_독서기록"


class SaveNoteRequest(BaseModel):
    path: str
    content: str  # frontmatter 포함 파일 전체 원문


class BookInfo(BaseModel):
    """frontmatter에 쓰는 책 정보. 빈 값은 기존 값을 건드리지 않는다."""
    title: str = ""
    author: str = ""
    isbn: str = ""
    cover: str = ""


class NewReviewRequest(BookInfo):
    folder: str
    read_date: str  # YYYY-MM


class LinkBookRequest(BookInfo):
    path: str


def read_text(file_path: Path) -> str:
    try:
        return file_path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return file_path.read_text(encoding="cp949")


def unquote(value: str) -> str:
    if value.startswith('"'):
        try:
            return str(json.loads(value))
        except ValueError:
            pass
    return value.strip('"').strip("'")


def with_frontmatter(text: str, updates: Dict[str, str]) -> str:
    """updates의 키만 바꾸거나 추가한다. 다른 키와 본문은 그대로."""
    lines = text.split("\n")
    end = None
    if lines[0].strip() == "---":
        end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
    head = lines[1:end] if end else []
    body = lines[end + 1:] if end else ["", *lines]
    for key, value in updates.items():
        line = f"{key}: {value if key == 'read_date' else json.dumps(value, ensure_ascii=False)}"
        index = next((i for i, old in enumerate(head) if old.partition(":")[0].strip() == key), None)
        if index is None:
            head.append(line)
        else:
            head[index] = line
    return "\n".join(["---", *head, "---", *body])


def book_fields(book: BookInfo) -> Dict[str, str]:
    fields = {key: getattr(book, key).strip() for key in ("title", "author", "isbn", "cover")}
    if fields["cover"] and not fields["cover"].startswith(("https://", "http://")):
        raise HTTPException(status_code=400, detail="표지는 http(s) 주소여야 합니다")
    return {key: value for key, value in fields.items() if value}


def parse_frontmatter(text: str) -> Dict[str, str]:
    """최상단 --- ~ --- 블록의 단순 key: value 파싱 (PyYAML 불필요)."""
    lines = text.split("\n")
    if lines[0].strip() != "---":
        return {}
    meta: Dict[str, str] = {}
    for line in lines[1:]:
        if line.strip() == "---":
            return meta
        key, sep, value = line.partition(":")
        if sep:
            meta[key.strip()] = unquote(value.strip())
    return {}  # 닫는 --- 없음


def get_note_path(path: str) -> Path:
    """1_독서기록 안의 기존 .md 파일만 허용."""
    target = notebook.get_safe_path(path)
    root = (notebook.VAULT_PATH / LIBRARY_FOLDER).resolve()
    if not target.is_relative_to(root) or target.suffix.lower() != ".md":
        raise HTTPException(status_code=400, detail="Invalid review path")
    if not target.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return target


def build_graph() -> Tuple[list, list]:
    nodes, edges = [], []

    def walk(item: Path, parent_id: str):
        rel = item.relative_to(notebook.VAULT_PATH).as_posix()
        if item.is_dir():
            nodes.append({"path": rel, "name": item.name, "type": "folder", "read_date": None})
            for child in sorted(item.iterdir(), key=lambda p: p.name.lower()):
                if not child.name.startswith("."):
                    walk(child, rel)
        elif item.suffix.lower() == ".md":
            meta = parse_frontmatter(read_text(item))
            nodes.append({"path": rel, "name": meta.get("title") or item.stem, "type": "file",
                          "read_date": meta.get("read_date") or None, "cover": meta.get("cover") or None})
        else:
            return
        if parent_id:
            edges.append({"source": parent_id, "target": rel})

    root = notebook.VAULT_PATH / LIBRARY_FOLDER
    if root.is_dir():
        walk(root, "")
    return nodes, edges


@router.get("/graph")
def get_graph():
    nodes, edges = build_graph()
    return {"nodes": nodes, "edges": edges}


@router.get("/note")
def get_note(path: str = Query(...)):
    return {"path": path, "content": read_text(get_note_path(path))}


@router.post("/note")
def save_note(request: SaveNoteRequest):
    get_note_path(request.path).write_text(request.content, encoding="utf-8")
    notebook.sync_vault_to_git(f"Update review {request.path}")
    return {"status": "success", "path": request.path}


def fetch_google_books(query: str) -> dict:
    key = os.getenv("GOOGLE_BOOKS_API_KEY")
    if not key:
        raise HTTPException(status_code=503, detail="GOOGLE_BOOKS_API_KEY가 설정되지 않았습니다")
    url = "https://www.googleapis.com/books/v1/volumes?" + urllib.parse.urlencode(
        {"q": query, "maxResults": 20, "country": "KR"})
    request = urllib.request.Request(url, headers={"X-Goog-Api-Key": key})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.load(response)
    except (OSError, ValueError) as e:
        raise HTTPException(status_code=502, detail=f"책 검색 실패: {e}")


def search_kakao(query: str) -> list:
    """키가 없거나 실패하면 빈 목록: 호출부가 구글 북스로 넘어간다."""
    key = os.getenv("KAKAO_REST_API_KEY")
    if not key:
        return []
    url = "https://dapi.kakao.com/v3/search/book?" + urllib.parse.urlencode({"query": query, "size": 20})
    request = urllib.request.Request(url, headers={"Authorization": f"KakaoAK {key}"})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            documents = json.load(response).get("documents", [])
    except (OSError, ValueError) as e:
        print(f"카카오 책 검색 실패: {e}")
        return []
    return [{
        "title": d.get("title", ""),
        "author": ", ".join(d.get("authors", [])),
        "isbn": (d.get("isbn", "").split() or [""])[-1],  # "ISBN10 ISBN13"
        "cover": d.get("thumbnail", ""),
    } for d in documents]


@router.get("/search")
def search_books(q: str = Query(..., min_length=1)):
    books = search_kakao(q)
    if books:
        return sorted(books, key=lambda b: not b["cover"])
    for item in fetch_google_books(q).get("items", []):
        info = item.get("volumeInfo", {})
        ids = {i.get("type"): i.get("identifier") for i in info.get("industryIdentifiers", [])}
        cover = info.get("imageLinks", {}).get("thumbnail", "")
        books.append({
            "title": info.get("title", ""),
            "author": ", ".join(a.strip() for a in info.get("authors", [])),
            "isbn": ids.get("ISBN_13") or ids.get("ISBN_10") or "",
            "cover": cover.replace("http://", "https://").replace("&edge=curl", ""),
        })
    return sorted(books, key=lambda b: not b["cover"])  # 표지 있는 판본 먼저


@router.post("/review")
def create_review(request: NewReviewRequest):
    fields = book_fields(request)
    if "title" not in fields:
        raise HTTPException(status_code=400, detail="제목이 필요합니다")
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", request.read_date):
        raise HTTPException(status_code=400, detail="읽은 달은 YYYY-MM 형식이어야 합니다")
    folder = notebook.get_safe_path(request.folder)
    if not folder.is_relative_to((notebook.VAULT_PATH / LIBRARY_FOLDER).resolve()) or not folder.is_dir():
        raise HTTPException(status_code=400, detail="Invalid folder")

    # 기존 파일명 규칙: YYMM_제목.md
    slug = re.sub(r'[\\/:*?"<>|#^\[\]\s]+', "_", fields["title"]).strip("_.")
    slug = slug.encode()[:200].decode(errors="ignore")  # 파일명 255바이트 제한
    target = folder / f"{request.read_date[2:4]}{request.read_date[5:]}_{slug}.md"
    try:
        with target.open("x", encoding="utf-8") as f:
            f.write(with_frontmatter("", {**fields, "read_date": request.read_date}))
    except FileExistsError:
        raise HTTPException(status_code=409, detail="같은 이름의 독후감이 이미 있습니다")

    path = target.relative_to(notebook.VAULT_PATH.resolve()).as_posix()
    notebook.sync_vault_to_git(f"Create review {path}")
    return {"status": "success", "path": path}


@router.post("/book")
def link_book(request: LinkBookRequest):
    target = get_note_path(request.path)
    target.write_text(with_frontmatter(read_text(target), book_fields(request)), encoding="utf-8")
    notebook.sync_vault_to_git(f"Link book {request.path}")
    return {"status": "success", "path": request.path}
