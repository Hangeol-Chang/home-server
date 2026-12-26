"""실행: cd app && .venv/bin/python test_library.py"""
import tempfile
from pathlib import Path

from fastapi import HTTPException

from modules import library_manager as library
from modules import notebook_manager as notebook

with tempfile.TemporaryDirectory() as tmp:
    notebook.VAULT_PATH = Path(tmp)
    synced = []
    notebook.sync_vault_to_git = synced.append

    year = Path(tmp, library.LIBRARY_FOLDER, "2026")
    year.mkdir(parents=True)
    (year / "a.md").write_text('---\ntitle: "책: 부제"\nread_date: 2026-12\n---\n\n본문', encoding="utf-8")
    (year / "b.md").write_text("frontmatter 없음", encoding="utf-8")
    (year / "ignored.txt").write_text("x", encoding="utf-8")
    Path(tmp, "outside.md").write_text("keep", encoding="utf-8")

    nodes, edges = library.build_graph()
    assert [(n["name"], n["read_date"]) for n in nodes] == [
        (library.LIBRARY_FOLDER, None), ("2026", None), ("책: 부제", "2026-12"), ("b", None)]
    assert len(edges) == 3

    path = f"{library.LIBRARY_FOLDER}/2026/a.md"
    library.save_note(library.SaveNoteRequest(path=path, content="new"))
    assert library.get_note(path)["content"] == "new" and len(synced) == 1

    for bad in ("outside.md", f"{library.LIBRARY_FOLDER}/../outside.md", f"{library.LIBRARY_FOLDER}/2026/ignored.txt"):
        try:
            library.save_note(library.SaveNoteRequest(path=bad, content="hacked"))
            raise AssertionError(bad)
        except HTTPException as e:
            assert e.status_code == 400
    assert Path(tmp, "outside.md").read_text() == "keep" and len(synced) == 1


with tempfile.TemporaryDirectory() as tmp:
    notebook.VAULT_PATH = Path(tmp)
    root = Path(tmp, library.LIBRARY_FOLDER)
    root.mkdir()

    library.search_kakao = lambda q: []  # 구글 폴백 경로
    library.fetch_google_books = lambda q: {"items": [
        {"volumeInfo": {"title": "표지 없음"}},
        {"volumeInfo": {"title": "책", "authors": ["가", "나"],
                        "industryIdentifiers": [{"type": "ISBN_13", "identifier": "978"}],
                        "imageLinks": {"thumbnail": "http://x/c?id=1&edge=curl&a=1"}}}]}
    assert library.search_books("책")[0] == {
        "title": "책", "author": "가, 나", "isbn": "978", "cover": "https://x/c?id=1&a=1"}

    title = 'A/B: "따옴표"'
    new = dict(folder=library.LIBRARY_FOLDER, read_date="2026-12", title=title)
    path = library.create_review(library.NewReviewRequest(**new))["path"]
    assert path == f"{library.LIBRARY_FOLDER}/2612_A_B_따옴표.md"
    assert library.parse_frontmatter(library.get_note(path)["content"])["title"] == title

    Path(tmp, path).write_text("첫 줄\n---\n둘째 줄\n", encoding="utf-8")
    library.link_book(library.LinkBookRequest(path=path, title="새 제목", cover="https://x/c"))
    text = library.get_note(path)["content"]
    assert text.endswith("---\n\n첫 줄\n---\n둘째 줄\n")
    library.link_book(library.LinkBookRequest(path=path, cover="https://x/d"))
    meta = library.parse_frontmatter(library.get_note(path)["content"])
    assert meta == {"title": "새 제목", "cover": "https://x/d"}

    for bad, code in (({"folder": "."}, 400), ({"read_date": "2026-13"}, 400),
                      ({"cover": "javascript:x"}, 400), ({"title": " "}, 400), ({}, 409)):
        try:
            library.create_review(library.NewReviewRequest(**{**new, **bad}))
            raise AssertionError(bad)
        except HTTPException as e:
            assert e.status_code == code, (bad, e.detail)

print("ok")
