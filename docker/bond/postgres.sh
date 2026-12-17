# bond-docker.sh가 프로젝트 루트에서 불러옵니다.
pg_file=.env.bond-postgres

use_postgres() {
  set -a
  source "./${1:-$pg_file}"
  set +a
  base+=(-f compose.bond.pg.yaml)
}

sqlite_backup() {
  python3 docker/bond/backup.py
}

postgres_backup() {
  local dest
  umask 077
  mkdir -p "$HOME/bond_backups"
  dest=$(mktemp "$HOME/bond_backups/bond-XXXXXXXX.dump")
  if "${base[@]}" exec -T db pg_dump -U postgres -d bond -Fc > "$dest" &&
     "${base[@]}" exec -T db pg_restore --list < "$dest" > /dev/null; then
    echo "PostgreSQL 백업 완료 $dest"
  else
    echo "백업 실패 · 불완전한 파일 $dest" >&2
    return 1
  fi
}

init_postgres() {
  local snapshot pending=.env.bond-pg-pending
  if [[ -f "$pg_file" ]]; then
    echo "이미 PostgreSQL 모드입니다. bash bond-docker.sh db-info 로 확인하세요."
    return 1
  fi
  if [[ ! -s backend/db.sqlite3 ]]; then echo "SQLite 파일이 없습니다."; return 1; fi
  if [[ ! -f "$pending" ]]; then
    python3 - <<'PY'
import os
import secrets
os.umask(0o077)
with open(".env.bond-pg-pending", "x") as out:
    for key in ["BOND_DB_ADMIN", "BOND_PG_PASSWORD"]:
        print(key, secrets.token_hex(32), sep="=", file=out)
PY
  fi
  use_postgres "$pending"
  "${base[@]}" config --quiet
  "${base[@]}" build web
  "${base[@]}" up -d --wait db
  "${base[@]}" stop web
  snapshot=$(sqlite_backup)
  echo "SQLite 백업 완료 $snapshot"
  "${base[@]}" run --rm --no-deps -T \
    -v "$snapshot:/tmp/bond-source.sqlite3:ro" \
    -e BOND_SNAPSHOT=/tmp/bond-source.sqlite3 web python manage.py copy_bond_db
  mv "$pending" "$pg_file"
  postgres_backup
  echo "다음 실행 명령은 bash bond-docker.sh gpu 입니다."
}
