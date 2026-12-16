import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods

from .collections_rules import payment_status
from .models import AccountStatement, Loan
from .promise_status import preview_changes
from .statements import prepare_statement, save_statement

SALT = "customers.statement.preview.v1"


def admin_loan(request, pk):
    if not request.user.is_superuser:
        raise PermissionDenied
    return get_object_or_404(Loan.objects.select_for_update(), pk=pk)


def validate_history(old, candidate):
    if not old:
        return
    for field, day in (("charges", "due"), ("deposits", "posted")):
        def entries(statement):
            return {row["id"]: (row[day], row["amount"], row.get("principal"), row.get("interest")) for row in getattr(statement, field)}
        if not entries(old).items() <= entries(candidate).items():
            raise ValueError("기존 약정 또는 입금 거래가 누락·변경됐습니다. 전체 자료를 확인하세요.")


def summary(statement):
    if not statement:
        return None
    return {
        "checked": statement.checked_at,
        "charges": len(statement.charges),
        "count": len(statement.deposits),
        "amount": sum(row["amount"] for row in statement.deposits),
    }


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
@transaction.atomic
def bank_import(request, pk):
    loan = admin_loan(request, pk)
    old = AccountStatement.objects.filter(loan=loan).first()
    context = {"loan": loan, "old": summary(old), "account": old.account if old else ""}
    if request.method == "POST":
        version = [request.user.pk, pk, loan.primary_owner_id, loan.secondary_owner_id,
                   old.checked_at.isoformat() if old else None]
        try:
            action = request.POST.get("action")
            if action == "preview":
                upload = request.FILES.get("statement")
                if not upload or upload.size > 256 * 1024:
                    raise ValueError("256KB 이하의 JSON 파일을 선택하세요.")
                data = json.loads(upload.read().decode("utf-8-sig"))
            elif action == "apply":
                signed = signing.loads(request.POST.get("token", ""), salt=SALT, max_age=600)
                if signed["version"] != version or request.POST.get("confirmed") != "yes":
                    raise ValueError("반영 확인 또는 자료 상태가 달라졌습니다. 다시 미리보기 하세요.")
                data = signed["data"]
            else:
                raise ValueError("먼저 파일을 미리보기 하세요.")
            if not isinstance(data, dict) or type(data.get("loan_id", pk)) is not int or data.get("loan_id", pk if old else None) != pk:
                raise ValueError("채권 번호(loan_id)를 확인하세요. 최초 연결 시 필수입니다.")
            candidate, changed = prepare_statement(loan, data, old)
            if not changed:
                raise ValueError("이미 반영한 자료입니다.")
            if AccountStatement.objects.filter(account=candidate.account).exclude(loan=loan).exists():
                raise ValueError("다른 채권에 연결된 가상계좌입니다.")
            validate_history(old, candidate)
            if action == "apply":
                with transaction.atomic():
                    save_statement(candidate)
                messages.success(request, "가상계좌 입금자료를 반영했습니다.")
                return redirect("bank_import", pk)
            ids = {row["id"] for row in old.deposits} if old else set()
            new = [row for row in candidate.deposits if row["id"] not in ids]
            loan.statement = candidate
            days, stage = payment_status(loan, timezone.localdate())
            context.update({
                "charges": candidate.charges, "preview": summary(candidate), "new": new, "stage": stage, "days": days,
                "amount": sum(row["amount"] for row in new),
                "new_account": candidate.account,
                "promise_changes": preview_changes(loan, old, candidate),
                "token": signing.dumps({"data": data, "version": version}, salt=SALT, compress=True),
            })
        except signing.BadSignature:
            context["error"] = "미리보기 유효시간이 지났거나 자료가 변경됐습니다. 다시 확인하세요."
        except (UnicodeError, json.JSONDecodeError, TypeError, KeyError, OverflowError, RecursionError, IntegrityError):
            context["error"] = "자료 형식 또는 연결 계좌를 확인하세요. 반영되지 않았습니다."
        except ValueError as exc:
            context["error"] = str(exc)
    return render(request, "customers/bank_import.html", context)


@login_required
@never_cache
@require_GET
@transaction.atomic
def demo_file(request, pk):
    loan = admin_loan(request, pk)
    old = get_object_or_404(AccountStatement, loan=loan, account="DEMO-VA-001")
    if loan.customer.member_number != "DEMO-BANK":
        raise Http404
    now = timezone.now()
    charges = old.charges
    deposits = [{key: row[key] for key in ("id", "posted", "amount", "posted_at") if key in row} for row in old.deposits]
    remaining = sum(r["amount"] for r in charges if r["due"] <= timezone.localdate(now).isoformat())
    remaining -= sum(r["amount"] for r in deposits)
    if remaining > 0:
        deposits.append({"id": "demo-" + now.strftime("%Y%m%d%H%M%S%f"),
                         "posted": timezone.localdate(now).isoformat(), "posted_at": now.isoformat(), "amount": remaining})
    response = JsonResponse({"loan_id": pk, "complete": True, "account": old.account,
                             "checked_at": now.isoformat(), "charges": charges, "deposits": deposits})
    response["Content-Disposition"] = 'attachment; filename="demo-statement.json"'
    return response
