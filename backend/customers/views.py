from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Value
from django.db.models.functions import Replace
from django.http import HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from .access import assigned_loans
from .collections_rules import notice_for_days, overdue_charges, payment_status
from .desk_tools import call_context, dial_number
from .forms import CustomerForm, SearchForm, SEARCH_FIELDS
from .models import PlanReview
from .portfolio import portfolio
from .privacy import mask_account, mask_address, mask_phone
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


PRIVATE_FIELDS = {
    "phone": ("휴대폰번호", mask_phone),
    "address": ("집주소", mask_address),
    "work_address": ("직장주소", mask_address),
    "account_number": ("계좌번호", mask_account),
    "work_phone": ("직장 유선번호", mask_phone),
}


@login_required
@never_cache
@require_POST
def customer_value(request, pk):
    loan = get_object_or_404(assigned_loans(request.user), pk=pk)
    fields = request.POST.getlist("field")
    if len(fields) != 1 or fields[0] not in PRIVATE_FIELDS:
        return HttpResponseBadRequest()
    return JsonResponse({"value": getattr(loan.customer, fields[0])})


@login_required
@never_cache
@require_POST
def customer_dial(request, pk):
    loan = get_object_or_404(assigned_loans(request.user), pk=pk)
    number = dial_number(loan.customer)
    if not number:
        return HttpResponseBadRequest()
    return JsonResponse({"number": number})


@login_required
@never_cache
@require_POST
def customer_form(request, pk):
    loan = get_object_or_404(assigned_loans(request.user), pk=pk)
    return render(request, "customers/customer_form.html", {"form": CustomerForm(instance=loan.customer)})


@login_required
@never_cache
@require_POST
@transaction.atomic
def edit_customer(request, pk):
    loan = get_object_or_404(assigned_loans(request.user).select_for_update(), pk=pk)
    customer = loan.customer
    # 생략한 필드는 현재 DB 값으로 검증하고 실제로 제출한 변경분만 저장합니다.
    fields = CustomerForm.Meta.fields
    data = {key: request.POST.get(key, getattr(customer, key)) for key in fields}
    serializer = CustomerSerializer(data=data, context={"form_options": {"instance": customer}})
    if not serializer.is_valid():
        return render(request, "customers/customer_form.html", {"action": "edit", "form": serializer.form})
    form = serializer.form
    changed = [key for key in form.changed_data if key in request.POST]
    if changed:
        form.save(commit=False).save(update_fields=changed)
    messages.success(request, "고객정보를 저장했습니다.")
    if request.headers.get("X-Customer-Form") == "1":
        return HttpResponse(status=204)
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
    if request.POST.get("field") == "phone":
        # 검색한 원본 번호를 검색창에 다시 채우지 않습니다.
        serializer.form.data = request.POST.copy()
        serializer.form.data["query"] = ""
    return render_loan_detail(request, loan, loans, action="search", search=serializer.form, results=results)


def render_loan_detail(request, loan, loans, *, action=None, search=None, results=None):
    private_fields = [
        (key, label, mask(getattr(loan.customer, key)))
        for key, (label, mask) in PRIVATE_FIELDS.items()
    ]
    search = search or SearchForm()
    today = timezone.localdate()
    days, stage = payment_status(loan, today)
    latest_plan = PlanReview.objects.filter(pk__in=loan.adjustments.filter(kind="rehab").values("approved_review_id")).select_related("scan").defer("scan__original").first()
    return render(request, "customers/workspace.html", {
        "latest_plan": latest_plan,
        **call_context(request, loan),
        "action": action, "search": search, "results": results, "loans": loans, "loan": loan,
        "private_fields": private_fields, "days": days, "stage": stage,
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
