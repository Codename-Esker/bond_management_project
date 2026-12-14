from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import OuterRef, Q, Subquery
from django.http import HttpResponseBadRequest, HttpResponseForbidden
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .access import assigned_loans
from .collections_rules import payment_status
from .daily_recovery import daily_recovery
from .models import Adjustment
from .serializers import AssignLoansSerializer, OpenLoansSerializer, PortfolioSearchSerializer


def filter_loans(visible, filters):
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
        value = filters.get(key, "")
        criteria.append((key, label, value))
        if value:
            visible = visible.filter(**{lookup: value})
    owners = []
    for key, label in [("primary_owner", "정담당자"), ("secondary_owner", "부담당자")]:
        value = filters.get(key, "")
        owners.append((key, label, value))
        if value == "none":
            visible = visible.filter(**{key: None})
        elif value:
            visible = visible.filter(**{key: int(value)})
    return visible, staff, criteria, owners


def employees():
    return get_user_model().objects.filter(is_active=True, is_superuser=False).order_by("username")


def portfolio(request, visible, filters=None):
    visible, staff, criteria, owners = filter_loans(visible, filters or {})
    workers = employees()
    plan = Adjustment.objects.filter(loan_id=OuterRef("pk"), kind="rehab")
    loans = list(visible.select_related("primary_owner", "secondary_owner", "statement")
                 .annotate(plan=Subquery(plan.values("approved_review__plan")[:1])))
    today = timezone.localdate()
    for loan in loans:
        loan.days, loan.stage = payment_status(loan, today)
    return render(request, "customers/portfolio.html", {
        "loans": loans, "workers": staff, "criteria": criteria, "owners": owners,
        "admin_mode": request.user.is_superuser, "employees": workers,
        "daily": daily_recovery(today, workers) if request.user.is_superuser else None,
    })


@login_required
@never_cache
@require_POST
def search_portfolio(request):
    serializer = PortfolioSearchSerializer(data=request.POST)
    if not serializer.is_valid():
        return HttpResponseBadRequest()
    return portfolio(request, assigned_loans(request.user), serializer.validated_data)


@login_required
@never_cache
@require_POST
def open_loans(request):
    serializer = OpenLoansSerializer(data=request.POST)
    if not serializer.is_valid():
        return HttpResponseBadRequest()
    filters = serializer.validated_data
    loans = assigned_loans(request.user)
    visible, _, _, _ = filter_loans(loans, filters)
    ids = set(filters["loans"])
    selected = [pk for pk in visible.values_list("pk", flat=True) if str(pk) in ids]
    if selected and len(selected) == len(ids):
        request.session["desk_loan_ids"] = selected
        return redirect("loan_detail", pk=selected[0])
    messages.error(request, "조회 목록에서 관리할 채권을 다시 선택해 주세요.")
    return portfolio(request, loans, filters)


@login_required
@never_cache
@require_POST
def assign_loans(request):
    if not request.user.is_superuser:
        return HttpResponseForbidden()
    serializer = AssignLoansSerializer(data=request.POST)
    if not serializer.is_valid():
        return HttpResponseBadRequest()
    filters = serializer.validated_data
    loans = assigned_loans(request.user)
    visible, _, _, _ = filter_loans(loans, filters)
    ids = set(filters["loans"])
    primary = filters["new_primary"]
    secondary = filters["new_secondary"]
    with transaction.atomic():
        allowed = {str(pk) for pk in employees().select_for_update().values_list("pk", flat=True)}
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
    return portfolio(request, loans, filters)
