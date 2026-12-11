from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q, Value
from django.db.models.functions import Replace
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache

from .collections_rules import payment_status
from .portfolio import portfolio
from .forms import CustomerForm, SearchForm, SEARCH_FIELDS
from .models import Loan, DemoCreditReport, CaseScan


def assigned_loans(user):
    loans = Loan.objects.select_related("customer").order_by("customer__member_number", "pk")
    if user.is_superuser:
        return loans
    return loans.filter(Q(primary_owner=user) | Q(secondary_owner=user))


@login_required
@never_cache
def workspace(request):
    return portfolio(request, assigned_loans(request.user))


@login_required
def loan_detail(request, pk):
    loans = assigned_loans(request.user)
    loan = get_object_or_404(loans.select_related("primary_owner", "secondary_owner", "statement"), pk=pk)
    selection = request.session.get("desk_loan_ids", [])
    if pk in selection:
        loans = loans.filter(pk__in=selection)
    action = request.POST.get("action") if request.method == "POST" else None
    form = CustomerForm(request.POST if action == "edit" else None, instance=loan.customer)
    search = SearchForm(request.POST if action == "search" else None)
    results = None
    if form.is_bound and form.is_valid():
        customer = form.save(commit=False)
        customer.save(update_fields=form.Meta.fields)
        messages.success(request, "고객정보를 저장했습니다.")
        return redirect("loan_detail", pk=pk)
    if search.is_bound and search.is_valid():
        field = search.cleaned_data["field"]
        candidates = loans
        if field == "phone":
            candidates = candidates.annotate(digits=Replace("customer__phone", Value("-"), Value("")))
        results = candidates.filter(**{SEARCH_FIELDS[field][1]: search.cleaned_data["query"]})
    today = timezone.localdate()
    days, stage = payment_status(loan, today)
    latest_plan = CaseScan.objects.filter(case__loan=loan, case__kind="rehab").exclude(plan={}).defer("original").order_by("-pk").first()
    return render(request, "customers/workspace.html", {
        "latest_plan": latest_plan,
        "action": action, "search": search, "results": results, "loans": loans, "loan": loan, "form": form, "days": days, "stage": stage,
    })


@login_required
@never_cache
def credit_report(request, pk):
    loan = get_object_or_404(assigned_loans(request.user).select_related("statement"), pk=pk)
    report = DemoCreditReport.objects.filter(customer=loan.customer).first()
    debts = list(report.debts.order_by("pk")) if report else []
    days, stage = payment_status(loan, timezone.localdate())
    return render(request, "customers/credit_report.html", {
        "loan": loan, "report": report, "debts": debts, "days": days, "stage": stage,
        "total": sum(debt.balance for debt in debts),
        "late_count": sum(debt.overdue > 0 for debt in debts),
        "late_amount": sum(debt.overdue for debt in debts),
    })


@login_required
@never_cache
def notice_preview(request, pk):
    loan = get_object_or_404(assigned_loans(request.user).select_related("statement"), pk=pk)
    today = timezone.localdate()
    days, stage = payment_status(loan, today)
    title = None
    for threshold, label in [(21, "기한이익상실 통지서"), (15, "내용증명"), (7, "독촉장")]:
        if days is not None and days >= threshold:
            title = label
            break

    overdue_amount = 0
    if title:
        # 약정일이 지난 회차만 집계하고, 오래된 회차부터 확정 입금을 충당합니다.
        charges = sum(row["amount"] for row in loan.statement.charges if row["due"] < today.isoformat())
        paid = sum(row["amount"] for row in loan.statement.deposits)
        overdue_amount = max(0, charges - paid)
    return render(request, "customers/notice_preview.html", {
        "loan": loan, "today": today, "days": days, "stage": stage,
        "notice_title": title, "overdue_amount": overdue_amount,
    })
