"""고정 가상 문서만 대상으로 하는 Django 내부 요청 실습."""
import hashlib
import os
import time
from datetime import date

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
import django
django.setup()

from django.contrib.auth import get_user_model
from django.db import connection, transaction
from django.test import Client
from django.urls import reverse
from config.celery import broker
from customers.models import Customer, Loan, ScanJob
from customers.scan_history import times

OLD = {'A': '996102a72f3ee2278bf04e2bac5ac3c5a699ac67a28eb3d0bf4421126ce0edd3', 'B': '267edaf41604364394f5b0cdedcf582b8005dbc757e1fd1c74a7333e860ceaec'}
DIGESTS = {'A': 'a018f28ff455d595716032c1846a5fba6e9aa1f74e40b1941d3051156fed335b', 'B': '9afc53160d9ae7a29c9ebde482ec04e26aa5fe34d0b3943acac363d807bef4b1'}
cfg = connection.settings_dict
if (connection.vendor, cfg["HOST"], cfg["NAME"], cfg["USER"], broker,
        os.getenv("BOND_IN_COMPOSE")) != ("postgresql", "bond-pg36", "bond_lab",
        "bond_app", "redis://bond-redis:6379/0", "1"):
    raise SystemExit("실습 환경 불일치")
if {n: hashlib.sha256(data).hexdigest() for n, data in PDF.items()} != DIGESTS:
    raise SystemExit("원본 가상 PDF 2개가 필요합니다.")


def inspect_pdf(n, data, version):
    from customers.ai_client import call_ai
    extracted = call_ai("/document/extract", data)
    text = extracted.get("text", "").strip()
    result = call_ai("/document/analyze", {"text": text}) if text else {}
    expected = {"사건번호": "2026개회00001", "월 변제금": 300000, "변제횟수": 36,
                "총 변제예정액": 10800000, "당사 배정액": 1800000 if n == "A" else None}
    valid = (result.get("document_type") == "변제계획서" and result.get("fields") == expected
             and result.get("amount_check") == "일치")
    print(version, n, extracted.get("methods", []), result.get("status", "EXTRACT_ERROR"),
          "항목 일치" if valid else "항목 미확인")
    return valid


if ACTION == "inspect":
    for name in "AB":
        if hashlib.sha256(ORIGINAL[name]).hexdigest() != OLD[name]:
            raise SystemExit("기존 실습 PDF가 일치하지 않습니다.")
        inspect_pdf(name, ORIGINAL[name], "기존")
checks = [inspect_pdf(n, PDF[n], "수정") for n in "AB"]
if not all(checks):
    raise SystemExit("수정본 판독 실패 · DB 변경 없이 중지")
if ACTION == "inspect":
    print("사전 점검 PASS 2/2 · DB 변경 없음")
    raise SystemExit(0)
if ACTION != "test":
    raise SystemExit("작업 지정 오류")


@transaction.atomic
def prepare():
    user, new = get_user_model().objects.get_or_create(username="bond36_pdf_lab",
        defaults={"first_name": "문서실습36"})
    if new:
        user.set_unusable_password()
        user.save(update_fields=["password"])
    if user.has_usable_password() or user.is_superuser or user.is_staff or not user.is_active or user.first_name != "문서실습36":
        raise SystemExit("실습 계정 충돌")
    customer, created = Customer.objects.get_or_create(member_number="LAB-36-PDF",
        defaults=dict(name="가상문서실습", birth_prefix="000101", phone="01000000000"))
    if new != created or customer.name != "가상문서실습":
        raise SystemExit("실습 고객 충돌")
    docs = {}
    for n in "AB":
        key = "LAB-36-PDF-" + n
        if created:
            loan = Loan.objects.create(customer=customer, contract_number=key, primary_owner=user,
                name="문서실습 " + n, principal=10800000, balance=10800000, payment_day=10,
                start_date=date(2026,1,10), due_date=date(2029,1,10), repayment="원리금균등상환", installment=300000)
            case = loan.adjustments.create(kind="rehab", reference="2026개회00001")
            case.scans.create(filename=key+".pdf", original=PDF[n], status="실습")
        loan = Loan.objects.get(customer=customer, contract_number=key, primary_owner=user)
        case = loan.adjustments.get(kind="rehab")
        scan = case.scans.select_for_update().get(is_capture=False)
        if bytes(scan.original) != PDF[n]:
            if (hashlib.sha256(bytes(scan.original)).hexdigest() != OLD[n]
                    or case.approved_review_id or scan.status != "실습" or scan.plan
                    or scan.filename != key + ".pdf" or case.reference != "2026개회00001"
                    or ScanJob.objects.filter(scan_id=scan.pk, status__in=["QUEUED", "RUNNING"]).exists()):
                raise SystemExit("기존 자료 변경 또는 작업 진행 중 · 교체 중지")
            scan.original = PDF[n]
            scan.save(update_fields=["original"])
        if bytes(scan.original) != PDF[n] or case.approved_review_id:
            raise SystemExit("실습 문서 변경 감지 · 덮어쓰기 중지")
        docs[n] = (loan.pk, scan.pk)
    return user, docs


def run(client, user, n, ids):
    url = reverse("background_scan", args=ids)
    response = client.post(url, {"action":"compare_original"})
    job = response.headers.get("X-Job-ID")
    if response.status_code not in (200,202) or not job or response.json().get("job_id") != job:
        raise SystemExit(f"{n} 접수 불일치 · HTTP {response.status_code} · 중복 작업 확인")
    print(f"{n} 접수 job_id={job}")
    deadline = time.monotonic() + 330
    while time.monotonic() < deadline:
        response = client.get(url)
        if response.status_code != 200 and response.status_code != 202:
            raise SystemExit(f"조회 실패 HTTP {response.status_code}")
        data = response.json()
        if data.get("job_id") != job:
            raise SystemExit("다른 작업 감지")
        if data["status"] not in ("QUEUED","RUNNING"):
            break
        time.sleep(1)
    else:
        raise SystemExit("조회 시간 초과 · history로 확인하세요.")
    row = ScanJob.objects.get(pk=job, user_id=user.pk, loan_id=ids[0], scan_id=ids[1])
    expected = ("DONE","MATCH") if n=="A" else ("REVIEW","CHECK_ORIGINAL")
    ok = (row.status,row.result_code) == expected and data["status"] == row.status
    ok = bool(ok and row.started_at and row.finished_at)
    if n=="B":
        ok = ok and data.get("message") == "원본 확인 필요 · 당사 배정액"
    print(n, row.status, row.result_code, "대기/처리/전체 ms", times(row), "PASS" if ok else "확인 필요")
    return ok


user, docs = prepare()
client = Client(HTTP_HOST="localhost")
client.force_login(user)
try:
    results = [run(client, user, n, docs[n]) for n in "AB"]
finally:
    client.logout()
if not all(results):
    raise SystemExit("일부 판정 불일치 · history와 logs 확인")
print("PASS 2/2 · Redis 상태 및 PostgreSQL 작업 이력 일치")
