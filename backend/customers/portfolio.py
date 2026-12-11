from django.contrib import messages
from django.contrib.auth import get_user_model
from django.db.models import OuterRef, Q, Subquery
from django.http import HttpResponseBadRequest, HttpResponseForbidden
from django.db import transaction
from .daily_recovery import daily_recovery
from django.shortcuts import redirect, render
from django.utils import timezone

from .collections_rules import payment_status
from .models import CaseScan


def portfolio(request, visible):
    staff = get_user_model().objects.filter(
        Q(pk__in=visible.values("primary_owner_id")) |
        Q(pk__in=visible.values("secondary_owner_id"))
    ).order_by("first_name", "username")
    fields = [
        ("member", "회원번호", "customer__member_number__icontains"),
        ("customer", "이름", "customer__name__icontains"),
        ("product", "대출명", "name__icontains"),
        ("birth", "주민번호 앞자리", "customer__birth_prefix__startswith"),
    ]
    criteria = []
    for key, label, lookup in fields:
        value = request.POST.get(key, "").strip()
        criteria.append((key, label, value))
        if value:
            visible = visible.filter(**{lookup: value})
    owners = []
    for key, label in [("primary_owner", "정담당자"), ("secondary_owner", "부담당자")]:
        value = request.POST.get(key, "")
        owners.append((key, label, value))
        if value == "none":
            visible = visible.filter(**{key: None})
        elif value:
            if not value.isascii() or not value.isdigit() or len(value) > 18:
                return HttpResponseBadRequest()
            visible = visible.filter(**{key: int(value)})
    action = request.POST.get("action")
    if request.method == "POST" and action not in ("search", "open", "assign"):
        return HttpResponseBadRequest()
    employees = get_user_model().objects.filter(is_active=True, is_superuser=False).order_by("username")
    if action == "assign":
        if not request.user.is_superuser:
            return HttpResponseForbidden()
        ids = set(request.POST.getlist("loans"))
        primary = request.POST.get("new_primary", "")
        secondary = request.POST.get("new_secondary", "")
        with transaction.atomic():
            allowed = {str(pk) for pk in employees.select_for_update().values_list("pk", flat=True)}
            rows = visible.select_related(None).select_for_update().values_list(
                "pk", "primary_owner_id", "secondary_owner_id"
            )
            picked = [row for row in rows if str(row[0]) in ids]
            choices = {"primary_owner_id": primary, "secondary_owner_id": secondary}
            if not picked or len(picked) != len(ids):
                messages.error(request, "현재 조회 목록에서 채권을 선택해 주세요.")
            elif not any(choices.values()) or any(v not in allowed | {"", "none"} for v in choices.values()):
                messages.error(request, "변경할 담당자 또는 미배정을 선택해 주세요.")
            else:
                changes = {key: None if value == "none" else int(value)
                           for key, value in choices.items() if value}
                for _, current_primary, current_secondary in picked:
                    final_primary = changes.get("primary_owner_id", current_primary)
                    final_secondary = changes.get("secondary_owner_id", current_secondary)
                    if final_primary is not None and final_primary == final_secondary:
                        messages.error(request, "같은 직원이 정·부담당자가 되는 채권이 있어 저장하지 않았습니다.")
                        break
                else:
                    visible.filter(pk__in=[row[0] for row in picked]).update(**changes)
                    messages.success(request, f"{len(picked)}건의 담당자를 지정했습니다.")
                    return redirect("workspace")
    if action == "open":
        ids = set(request.POST.getlist("loans"))
        selected = [pk for pk in visible.values_list("pk", flat=True) if str(pk) in ids]
        if selected and len(selected) == len(ids):
            request.session["desk_loan_ids"] = selected
            return redirect("loan_detail", pk=selected[0])
        messages.error(request, "조회 목록에서 관리할 채권을 다시 선택해 주세요.")
    plan = CaseScan.objects.filter(case__loan_id=OuterRef("pk"), case__kind="rehab").exclude(plan={}).order_by("-pk")
    loans = list(visible.select_related("primary_owner", "secondary_owner", "statement")
                 .annotate(plan=Subquery(plan.values("plan")[:1])))
    today = timezone.localdate()
    for loan in loans:
        loan.days, loan.stage = payment_status(loan, today)
    return render(request, "customers/portfolio.html", {
        "loans": loans, "workers": staff, "criteria": criteria, "owners": owners,
        "admin_mode": request.user.is_superuser, "employees": employees,
        "daily": daily_recovery(today, employees) if request.user.is_superuser else None,
    })
