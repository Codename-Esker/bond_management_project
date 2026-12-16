from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from .access import assigned_loans
from .models import CollectionEntry
from .promise_status import for_loan


class EntryForm(forms.ModelForm):
    class Meta:
        model = CollectionEntry
        fields = ("channel", "result", "promise_date", "promise_amount", "follow_up", "note")
        widgets = {
            "promise_date": forms.DateInput(attrs={"type": "date"}),
            "follow_up": forms.DateInput(attrs={"type": "date"}),
            "note": forms.Textarea(attrs={"rows": 3, "placeholder": "활동 내용을 기록하세요. 주민번호와 계좌번호는 입력하지 마세요."}),
        }

    def clean(self):
        data = super().clean()
        for field in ("promise_date", "follow_up"):
            if data.get(field) and data[field] < timezone.localdate():
                self.add_error(field, "오늘 이후 날짜를 선택해 주세요. 오늘도 가능합니다.")
        if data.get("result") == "납입 약속":
            if not data.get("promise_date") and "promise_date" not in self.errors:
                self.add_error("promise_date", "납입 약속일을 입력해 주세요.")
            if not data.get("promise_amount") and "promise_amount" not in self.errors:
                self.add_error("promise_amount", "약속 금액은 1원 이상이어야 합니다.")
        elif data.get("promise_date") or data.get("promise_amount") is not None:
            self.add_error("result", "약속 정보를 저장하려면 납입 약속을 선택해 주세요.")
        if data.get("result") == "재연락 요청" and not data.get("follow_up") and "follow_up" not in self.errors:
            self.add_error("follow_up", "다음 연락일을 입력해 주세요.")
        return data


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def collection_log(request, pk):
    loan = get_object_or_404(assigned_loans(request.user), pk=pk)
    form = EntryForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        entry = form.save(commit=False)
        entry.loan = loan
        entry.author = request.user
        entry.save()
        messages.success(request, "회수 활동을 저장했습니다.")
        return redirect("collection_log", pk=pk)

    entries = loan.collection_entries.select_related("author")
    channel = request.GET.get("channel", "")
    if channel in dict(CollectionEntry.CHANNELS):
        entries = entries.filter(channel=channel)
    else:
        channel = ""
    page = Paginator(entries, 10).get_page(request.GET.get("page"))
    if any(entry.promise_date for entry in page):
        statuses = for_loan(loan)
        for entry in page:
            entry.progress = statuses.get(entry.pk)
    return render(request, "customers/collection_log.html", {
        "loan": loan, "form": form, "channels": CollectionEntry.CHANNELS,
        "channel": channel, "page": page,
    })
