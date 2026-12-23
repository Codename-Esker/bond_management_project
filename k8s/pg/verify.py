"""Django의 실제 연결과 실습용 표식만 점검합니다."""
import os, sys, time
from uuid import uuid4

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
import django
django.setup()

from django.db import connection, OperationalError
from customers.models import Customer, Loan

cfg = connection.settings_dict
if (connection.vendor, cfg["HOST"], cfg["NAME"], cfg["USER"]) != (
    "postgresql", "bond-pg36", "bond_lab", "bond_app"
):
    raise SystemExit("실습 DB 연결 설정 불일치")
# 실제 웹 Pod에서 Service를 통해 인증과 SELECT 성공까지 확인합니다.
cfg["OPTIONS"] = {**cfg.get("OPTIONS", {}), "connect_timeout": 3}
deadline = time.monotonic() + 60
while True:
    try:
        with connection.cursor() as cur:
            cur.execute("SELECT current_database(), current_user")
            if cur.fetchone() != ("bond_lab", "bond_app"):
                raise SystemExit("DB 또는 계정 불일치")
        break
    except OperationalError as exc:
        connection.close()
        transient = ("connection refused", "timeout", "starting up", "shutting down",
                     "temporarily unavailable", "server closed the connection", "no route to host")
        if not any(t in str(exc).lower() for t in transient) or time.monotonic() >= deadline:
            raise
        print("Django → PostgreSQL 연결 대기 중", file=sys.stderr, flush=True)
        time.sleep(2)

with connection.cursor() as cur:
    if os.environ.get("PROBE_WRITE") == "yes":
        cur.execute("CREATE TABLE IF NOT EXISTS step36_probe (id integer PRIMARY KEY, marker uuid NOT NULL)")
        cur.execute("INSERT INTO step36_probe VALUES (1, %s) ON CONFLICT (id) DO UPDATE SET marker=EXCLUDED.marker", [str(uuid4())])
    cur.execute("SELECT marker FROM step36_probe WHERE id=1")
    row = cur.fetchone()
    if not row:
        raise SystemExit("기존 표식 없음 · 재배포하지 말고 DB를 확인하세요.")
    marker = row[0]
print("PostgreSQL bond_lab", marker, "Customer", Customer.objects.count(), "Loan", Loan.objects.count())
