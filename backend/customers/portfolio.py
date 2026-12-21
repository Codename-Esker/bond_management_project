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

from .access import assigned_loans, employees
from .collections_rules import payment_status
from .daily_recovery import daily_recovery
from .models import Adjustment
from .serializers import AssignLoansSerializer, OpenLoansSerializer, PortfolioSearchSerializer


SEARCH_FIELDS = (
    ("member", "회원번호", "customer__member_number__icontains"),
    ("customer", "이름", "customer__name__icontains"),
    ("product", "대출명", "name__icontains"),
    ("birth", "주민번호 앞자리", "customer__birth_prefix__startswith"),
)
OWNER_FIELDS = (("primary_owner", "정담당자"), ("secondary_owner", "부담당자"))


def filter_loans(loans, filters):
    conditions = {lookup: filters[key] for key, _, lookup in SEARCH_FIELDS if filters.get(key)}
    for key, _ in OWNER_FIELDS:
        value = filters.get(key)
        if value:
            conditions[key] = None if value == "none" else int(value)
    return loans.filter(**conditions)


def selected_loans(loans, filters):
    """화면에서 보낸 번호도 현재 권한과 검색 조건 안에서 다시 확인합니다."""
    return filter_loans(loans, filters).filter(pk__in=filters["loans"])


def portfolio(request, visible, filters=None):
    filters = filters or {}
    staff = get_user_model().objects.filter(
        Q(pk__in=visible.values("primary_owner_id")) |
        Q(pk__in=visible.values("secondary_owner_id"))
    ).only("first_name", "last_name", "username").order_by("first_name", "username")
    criteria = [(key, label, filters.get(key, "")) for key, label, _ in SEARCH_FIELDS]
    owners = [(key, label, filters.get(key, "")) for key, label in OWNER_FIELDS]
    visible = filter_loans(visible, filters)
    workers = employees()
    plan = Adjustment.objects.filter(loan_id=OuterRef("pk"), kind="rehab")
    loans = (
        visible.select_related("primary_owner", "secondary_owner", "statement")
        .only(
            "name", "principal", "balance", "start_date", "due_date", "payment_day",
            "repayment", "installment", "customer__member_number", "customer__name",
            "customer__birth_prefix", "statement__checked_at", "statement__charges",
            "statement__deposits", "primary_owner__username", "primary_owner__first_name",
            "primary_owner__last_name", "secondary_owner__username",
            "secondary_owner__first_name", "secondary_owner__last_name",
        )
        .annotate(plan=Subquery(plan.values("approved_review__plan")[:1]))
    )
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
    selected = list(selected_loans(loans, filters).values_list("pk", flat=True))
    if selected and len(selected) == len(filters["loans"]):
        request.session["desk_loan_ids"] = selected
        return redirect("loan_detail", pk=selected[0])
    messages.error(request, "조회 목록에서 관리할 채권을 다시 선택해 주세요.")
    return portfolio(request, loans, filters)


@transaction.atomic
def update_owners(loans, filters):
    """직원, 채권 순으로 잠그고 선택한 모든 채권이 유효할 때만 일괄 변경합니다."""
    changes = filters["changes"]
    requested = set(changes.values()) - {None}
    allowed = employees().filter(pk__in=requested).order_by("pk").select_for_update()
    if not changes or set(allowed.values_list("pk", flat=True)) != requested:
        return "변경할 담당자 또는 미배정을 선택해 주세요."

    selected = selected_loans(loans, filters).order_by("pk")
    rows = list(selected.select_for_update(of=("self",)).values_list(
        "pk", "primary_owner_id", "secondary_owner_id"
    ))
    if not rows or len(rows) != len(filters["loans"]):
        return "현재 조회 목록에서 채권을 선택해 주세요."

    for _, primary, secondary in rows:
        primary = changes.get("primary_owner_id", primary)
        secondary = changes.get("secondary_owner_id", secondary)
        if primary is not None and primary == secondary:
            return "같은 직원이 정·부담당자가 되는 채권이 있어 저장하지 않았습니다."

    loans.filter(pk__in=filters["loans"]).update(**changes)
    return None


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
    error = update_owners(loans, filters)
    if error:
        messages.error(request, error)
        return portfolio(request, loans, filters)
    messages.success(request, f"{len(filters['loans'])}건의 담당자를 지정했습니다.")
    return redirect("workspace")
