#!/bin/bash
# DB/env 동기화 → Google Drive 루트의 home-server-bk/ (rclone remote: gdrive-bk)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
RCLONE="${RCLONE:-$HOME/.local/bin/rclone}"
REMOTE="gdrive-bk:home-server-bk"

TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
STAGE="$TMP/stage"; mkdir -p "$STAGE"

# sqlite는 .backup API로 일관된 스냅샷 (실행 중에도 안전)
python3 - "$ROOT/app/data" "$STAGE/app/data" <<'PY'
import sqlite3, sys, pathlib
src, dst = map(pathlib.Path, sys.argv[1:]); dst.mkdir(parents=True)
for f in src.glob("*.db"):
    s = sqlite3.connect(f); d = sqlite3.connect(dst / f.name)
    s.backup(d); d.close(); s.close()
PY

mkdir -p "$STAGE/app/env" "$STAGE/web"
cp -a "$ROOT/app/env/." "$STAGE/app/env/"
[ -f "$ROOT/web/.env" ] && cp -a "$ROOT/web/.env" "$STAGE/web/.env"

# 원본 구조 그대로 미러링(덮어쓰기). 로컬에서 지운 파일은 Drive에서도 삭제됨
"$RCLONE" sync "$STAGE" "$REMOTE" --checksum
echo "$(date -Is) backup ok"
