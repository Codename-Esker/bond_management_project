"""로컬 개발 DB를 프로젝트 밖에 백업합니다."""
import os
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

os.umask(0o077)
folder = Path.home() / "bond_backups"
folder.mkdir(exist_ok=True)
target = folder / datetime.now().strftime("step29-%Y%m%d-%H%M%S-%f.sqlite3")
with closing(sqlite3.connect("file:backend/db.sqlite3?mode=ro", uri=True)) as source:
    if not source.execute("SELECT 1 FROM django_migrations LIMIT 1").fetchone():
        raise SystemExit("기존 Django DB를 확인하세요.")
    with closing(sqlite3.connect(target)) as backup:
        source.backup(backup)
        if backup.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise SystemExit("백업 무결성 검사 실패")
print("DB 백업 완료", target)
