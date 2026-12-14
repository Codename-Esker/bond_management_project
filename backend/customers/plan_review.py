from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import OuterRef, Subquery
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods

from .access import assigned_loans
from .models import Adjustment, CaseScan, PlanReview


class ReviewForm(forms.Form):
    monthly = forms.IntegerField(label="월 변제금(원)", min_value=1, max_value=10**15)
    months = forms.IntegerField(label="변제기간(개월)", min_value=1, max_value=9999)
    count = forms.IntegerField(label="변제횟수(회)", min_value=1, max_value=9999)
    total = forms.IntegerField(label="총 변제금(원)", min_value=1, max_value=10**15)
    comment = forms.CharField(label="검토 메모", max_length=500, required=False, widget=forms.Textarea(attrs={"rows": 3}))
    checked = forms.BooleanField(label="원본과 사건번호 및 변제 조건을 대조했습니다.")

    def clean(self):
        data = super().clean()
        if all(k in data for k in ("monthly", "count", "total")):
            expected = data["monthly"] * data["count"]
            if expected != data["total"] and not data.get("comment"):
                self.add_error("comment", f"월 변제금 × 횟수({expected:,}원)가 총액과 다릅니다. 원본 확인 후 사유를 남겨 주세요.")
        return data


@login_required
@never_cache
@require_GET
def review_queue(request):
    if not request.user.is_superuser:
        raise PermissionDenied
    latest = PlanReview.objects.filter(scan_id=OuterRef("scan_id")).values("pk")[:1]
    pending = PlanReview.objects.filter(
        state="pending", pk=Subquery(latest), scan__case__kind="rehab", scan__is_capture=False,
    ).select_related("author", "scan__case__loan__customer").defer("scan__original").order_by("created")
    return render(request, "customers/review_queue.html", {"pending": pending})


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
@transaction.atomic
def review_plan(request, pk, doc):
    loan = get_object_or_404(assigned_loans(request.user), pk=pk)
    case = get_object_or_404(Adjustment.objects.select_for_update(), loan=loan, kind="rehab")
    scan = get_object_or_404(CaseScan.objects.defer("original"), case=case, is_capture=False, pk=doc)
    history = scan.reviews.select_related("author")
    last = history.first()
    current = case.approved_review
    active = current and current.scan_id == doc
    pending = last and last.state == "pending"
    version = f"{last.pk if last else 0}:{case.approved_review_id or 0}:{case.reference}"
    initial = last.plan if last else scan.plan
    form = ReviewForm(initial=initial)
    if request.method == "POST":
        action = request.POST.get("action")
        if action != "pending" and not request.user.is_superuser:
            raise PermissionDenied
        if action not in dict(PlanReview.STATES):
            return HttpResponseBadRequest("처리 유형을 확인하세요.")
        if request.POST.get("version") != version:
            messages.error(request, "검토 상태 또는 사건번호가 변경되었습니다. 최신 내용을 다시 확인하세요.")
            return redirect("plan_review", pk, doc)
        comment = request.POST.get("comment", "").strip()
        plan = None
        if action in ("returned", "withdrawn"):
            if (action == "returned" and not pending) or (action == "withdrawn" and not active):
                return HttpResponseBadRequest("현재 상태에서는 처리할 수 없습니다.")
            if not 1 <= len(comment) <= 500:
                messages.error(request, "반려 또는 승인 취소 사유를 1~500자로 입력하세요.")
            else:
                plan = current.plan if action == "withdrawn" else last.plan
        else:
            form = ReviewForm(request.POST)
            if form.is_valid():
                if (scan.case_reference and scan.case_reference != case.reference) or (pending and action == "approved" and last.reference != case.reference):
                    form.add_error(None, "등록 당시 사건번호와 다릅니다. 해당 사건의 서류를 다시 등록하세요.")
                else:
                    plan = {key: form.cleaned_data[key] for key in ("monthly", "months", "count", "total")}
        if plan is not None:
            event = scan.reviews.create(author=request.user, state=action, plan=plan,
                                   reference=case.reference, comment=comment)
            if action in ("approved", "withdrawn"):
                case.approved_review = event if action == "approved" else None
                case.save(update_fields=["approved_review"])
            messages.success(request, f"{event.get_state_display()} 처리했습니다.")
            return redirect("plan_review", pk, doc)
    return render(request, "customers/plan_review.html", {
        "loan": loan, "case": case, "scan": scan, "history": history, "current": current,
        "active": active, "pending": pending, "form": form, "version": version,
    })
