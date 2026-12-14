from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Value
from django.db.models.functions import Replace
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from .access import assigned_loans
from .desk_tools import call_context
from .collections_rules import notice_for_days, overdue_charges, payment_status
from .portfolio import portfolio
from .forms import CustomerForm, SearchForm, SEARCH_FIELDS
from .models import DemoCreditReport, PlanReview
from .serializers import CustomerSerializer, LoanSearchSerializer


@login_required
@never_cache
@require_GET
def workspace(request):
    return portfolio(request, assigned_loans(request.user))


def desk_loans(request, pk):
    loans = assigned_loans(request.user)
    loan = get_object_or_404(loans.select_related("primary_owner", "secondary_owner", "statement"), pk=pk)
    selection = request.session.get("desk_loan_ids", [])
    if pk in selection:
        loans = loans.filter(pk__in=selection)
    return loan, loans


@login_required
@never_cache
@require_GET
def loan_detail(request, pk):
    return render_loan_detail(request, *desk_loans(request, pk))


@login_required
@never_cache
@require_POST
def edit_customer(request, pk):
    loan, loans = desk_loans(request, pk)
    serializer = CustomerSerializer(data=request.POST, context={"form_options": {"instance": loan.customer}})
    if not serializer.is_valid():
        return render_loan_detail(request, loan, loans, action="edit", form=serializer.form)
    customer = serializer.form.save(commit=False)
    customer.save(update_fields=serializer.validated_data.keys())
    messages.success(request, "고객정보를 저장했습니다.")
    return redirect("loan_detail", pk=pk)


@login_required
@never_cache
@require_POST
def search_loan_detail(request, pk):
    loan, loans = desk_loans(request, pk)
    serializer = LoanSearchSerializer(data=request.POST)
    results = None
    if serializer.is_valid():
        field = serializer.validated_data["field"]
        candidates = loans
        if field == "phone":
            candidates = candidates.annotate(digits=Replace("customer__phone", Value("-"), Value("")))
        results = candidates.filter(**{SEARCH_FIELDS[field][1]: serializer.validated_data["query"]})
    return render_loan_detail(request, loan, loans, action="search", search=serializer.form, results=results)


def render_loan_detail(request, loan, loans, *, action=None, form=None, search=None, results=None):
    form = form or CustomerForm(instance=loan.customer)
    search = search or SearchForm()
    today = timezone.localdate()
    days, stage = payment_status(loan, today)
    latest_plan = PlanReview.objects.filter(pk__in=loan.adjustments.filter(kind="rehab").values("approved_review_id")).select_related("scan").defer("scan__original").first()
    return render(request, "customers/workspace.html", {
        "latest_plan": latest_plan,
        **call_context(request, loan),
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
    title = notice_for_days(days)

    overdue_amount = 0
    if title:
        charges = overdue_charges(loan.statement.charges, today)
        paid = sum(row["amount"] for row in loan.statement.deposits)
        overdue_amount = max(0, charges - paid)
    return render(request, "customers/notice_preview.html", {
        "loan": loan, "today": today, "days": days, "stage": stage,
        "notice_title": title, "overdue_amount": overdue_amount,
    })
