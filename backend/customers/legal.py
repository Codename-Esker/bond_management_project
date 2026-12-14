from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from .access import assigned_loans
from .models import LegalCase


class CaseForm(forms.ModelForm):
    note = forms.CharField(label="진행 내용", max_length=2000, widget=forms.Textarea(attrs={"rows": 3}))

    class Meta:
        model = LegalCase
        fields = ("court", "number", "filed_on", "amount", "status", "next_date")
        widgets = {
            field: forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"})
            for field in ("filed_on", "next_date")
        }

    def clean(self):
        data = super().clean()
        filed = data.get("filed_on")
        if filed and filed > timezone.localdate():
            self.add_error("filed_on", "접수일은 오늘 또는 이전 날짜를 선택하세요.")
        if data.get("number") and not data.get("court"):
            self.add_error("court", "사건번호와 함께 법원명을 입력하세요.")
        if data.get("status") == "종결":
            data["next_date"] = None
        elif filed and data.get("next_date") and data["next_date"] < filed:
            self.add_error("next_date", "확인일은 접수일보다 빠를 수 없습니다.")
        return data


def record_update(form, user):
    changes = []
    for key in form.Meta.fields:
        if form.initial.get(key) != form.cleaned_data[key]:
            old = form.initial.get(key)
            new = form.cleaned_data[key]
            changes.append(f"{form.fields[key].label} · {old if old not in (None, '') else '—'} → {new if new not in (None, '') else '—'}")
    case = form.save()
    case.events.create(author=user, status=case.status, note=form.cleaned_data["note"], changes="\n".join(changes))
    return case


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def legal_cases(request, pk, kind, case_id=None, deleting=False):
    types = dict(LegalCase.TYPES)
    if kind not in types:
        raise Http404
    if deleting and not request.user.is_superuser:
        raise PermissionDenied
    loan = get_object_or_404(assigned_loans(request.user), pk=pk)
    cases = loan.legal_cases.filter(kind=kind)
    case = get_object_or_404(cases, pk=case_id) if case_id else None
    version = case.updated_at.isoformat() if case else ""
    if case and request.method == "POST" and request.POST.get("version") != version:
        messages.error(request, "다른 변경이 있어 저장하지 않았습니다. 최신 내용을 확인해 주세요.")
        return redirect("legal_detail", pk, kind, case_id)
    events = case.events.select_related("author") if case else []
    form = None
    if deleting:
        if request.method == "POST":
            if request.POST.get("confirm") != "yes":
                return HttpResponseBadRequest("삭제 확인이 필요합니다.")
            removed, _ = cases.filter(pk=case_id, updated_at=case.updated_at).delete()
            if not removed:
                return HttpResponseBadRequest("최신 내용을 다시 확인하세요.")
            messages.success(request, "선택한 사건과 진행 이력을 삭제했습니다.")
            return redirect("legal_cases", pk, kind)
    else:
        instance = case or LegalCase(loan=loan, kind=kind)
        form = CaseForm(request.POST if request.method == "POST" else None, instance=instance)
        if form.is_valid():
            try:
                with transaction.atomic():
                    if case and not cases.select_for_update().filter(pk=case_id, updated_at=case.updated_at).first():
                        return HttpResponseBadRequest("최신 내용을 다시 확인하세요.")
                    saved = record_update(form, request.user)
            except IntegrityError:
                if not cases.exclude(pk=case_id).filter(court=instance.court, number=instance.number).exists():
                    raise
                form.add_error("number", "해당 법원 사건번호가 이미 등록되어 있습니다.")
            else:
                messages.success(request, "사건과 진행 이력을 저장했습니다.")
                return redirect("legal_detail", pk, kind, saved.pk)
    return render(request, "customers/legal.html", {
        "loan": loan, "types": LegalCase.TYPES, "kind": kind, "title": types[kind],
        "cases": cases, "case": case, "form": form, "events": events,
        "version": version, "deleting": deleting, "today": timezone.localdate(),
    })
