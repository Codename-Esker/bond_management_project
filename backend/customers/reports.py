from datetime import date

from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .access import assigned_loans
from .collections_rules import first_overdue_day, payment_status
from .models import CreditAccess, DemoCreditReport


def repayment_history(loan, today):
    statement = getattr(loan, "statement", None)
    if not statement:
        return {}
    checked = timezone.localdate(statement.checked_at)
    deposits = sorted(statement.deposits, key=lambda r: (r["posted"], r["id"]))
    available = sum(row["amount"] for row in deposits)
    history = []
    paid_count = overdue = 0
    first = None
    for number, row in enumerate(statement.charges, 1):
        due = date.fromisoformat(row["due"])
        if due > checked:
            break
        paid = min(available, row["amount"])
        available -= paid
        missing = row["amount"] - paid
        if not missing:
            status = "납입 완료"
            paid_count += 1
        elif first_overdue_day(due) <= checked:
            first = first or due
            overdue += missing
            status = "일부 납입" if paid else "미납"
        else:
            status = "일부 납입" if paid else "납입 예정"
        history.append(dict(row, number=number, paid=paid, status=status))
    latest_day = deposits[-1]["posted"] if deposits else None
    return {
        "latest_day": date.fromisoformat(latest_day) if latest_day else None,
        "latest_amount": sum(d["amount"] for d in deposits if d["posted"] == latest_day),
        "history": history[::-1], "paid_count": paid_count, "old": checked != today,
        "remaining": loan.installment_count - paid_count if loan.installment_count and loan.installment_count >= paid_count else None,
        "first": first, "overdue": overdue if checked == today and loan.balance else None,
        "deposits": deposits[::-1],
    }


@login_required
@never_cache
@require_GET
def contract_detail(request, pk):
    visible = assigned_loans(request.user)
    loan = get_object_or_404(visible.select_related("statement"), pk=pk)
    today = timezone.localdate()
    days, stage = payment_status(loan, today)
    case = loan.adjustments.filter(kind="rehab").select_related("approved_review").first()
    contracts = list(visible.filter(customer=loan.customer).select_related("statement"))
    for item in contracts:
        item.days, item.stage = payment_status(item, today)
    return render(request, "customers/contract_detail.html", {
        "loan": loan, "days": days, "stage": stage, "contracts": contracts,
        "balance_sum": sum(item.balance for item in contracts),
        "plan": case.approved_review.plan if case and case.approved_review else None,
        "score": loan.customer.scores.filter(as_of__lte=today).first(),
        **repayment_history(loan, today),
    })


@login_required
@never_cache
@require_GET
def credit_report(request, pk):
    loan = get_object_or_404(assigned_loans(request.user), pk=pk)
    customer = loan.customer
    today = timezone.localdate()
    report = DemoCreditReport.objects.filter(customer=customer, as_of__lte=today).first()
    debts = list(report.debts.order_by("pk")) if report else []
    late = [row for row in debts if row.overdue]
    scores = list(customer.scores.filter(as_of__lte=today)[:2])
    current = scores[0] if scores else None
    previous = scores[1] if len(scores) == 2 else None
    cards = []
    for name in ("nice", "kcb"):
        value = getattr(current, name, None)
        prior = getattr(previous, name, None)
        change = value - prior if value is not None and prior is not None else None
        cards.append((name.upper(), value, prior, change))
    total = sum(d.balance for d in debts)
    prior_report = None
    if report:
        prior_report = customer.credit_accesses.filter(
            report_date__lt=report.as_of,
        ).order_by("-report_date", "-pk").first()
    CreditAccess.objects.create(
        customer=customer, user=request.user, score=current, report_date=report.as_of if report else None,
        contracts=len(debts) if report else None, balance=total if report else None,
    )
    logs = customer.credit_accesses.select_related("user", "score")
    if not request.user.is_superuser:
        logs = logs.filter(user=request.user)
    return render(request, "customers/credit_report.html", {
        "loan": loan, "report": report, "debts": debts, "cards": cards, "score": current,
        "previous": previous, "logs": logs[:10], "standalone": request.GET.get("view") != "dialog",
        "lenders": len({d.lender for d in debts}), "late_lenders": len({d.lender for d in late}),
        "total": total, "late_count": len(late), "prior_report": prior_report,
        "contract_change": len(debts) - prior_report.contracts if prior_report else None,
        "balance_change": total - prior_report.balance if prior_report else None,
        "late_amount": sum(d.overdue for d in late),
        "first_late": min((d.overdue_since for d in late), default=None) if all(d.overdue_since for d in late) else None,
    })
