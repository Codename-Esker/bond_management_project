from collections import Counter
from datetime import date, timedelta

from django import forms
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .access import employees
from .models import AccountStatement


class PeriodForm(forms.Form):
    start = forms.DateField(label="시작일", widget=forms.DateInput(attrs={"type": "date"}))
    end = forms.DateField(label="종료일", widget=forms.DateInput(attrs={"type": "date"}))
    owner = forms.ChoiceField(label="정담당자", required=False)

    def clean(self):
        data = super().clean()
        start, end = data.get("start"), data.get("end")
        if not start or not end:
            return data
        if end > timezone.localdate():
            raise forms.ValidationError("종료일은 오늘까지 선택할 수 있습니다.")
        if start > end or (end - start).days >= 366:
            raise forms.ValidationError("시작일과 종료일을 순서대로, 최대 366일 이내로 선택하세요.")
        if (start - date.min).days <= (end - start).days:
            raise forms.ValidationError("직전 기간을 계산할 수 있는 날짜를 선택하세요.")
        return data


def ledger():
    names = {str(u.pk): u.get_full_name() or u.username for u in employees()}
    rows = []
    statements = AccountStatement.objects.select_related("loan__customer").only(
        "deposits", "loan__name", "loan__principal", "loan__customer__member_number",
        "loan__customer__name",
    )
    for statement in statements.iterator():
        for entry in statement.deposits:
            owners = entry.get("owners")
            if owners:
                primary, secondary = owners
                key = str(primary[0]) if primary[0] is not None else "none"
                label, assistant = primary[1], secondary[1]
            else:
                key, label, assistant = "unknown", "담당 미기록", "담당 미기록"
            names.setdefault(key, label)
            rows.append({
                "loan": statement.loan, "date": date.fromisoformat(entry["posted"]),
                "amount": entry["amount"], "ref": entry["id"], "owner": key,
                "primary": label, "secondary": assistant,
            })
    return names, rows


def summarize(rows, names, start, end, owner):
    length = (end - start).days + 1
    previous = start - timedelta(days=length)
    current = []
    by_owner = Counter({key: 0 for key in names if not owner or key == owner})
    counts = Counter()
    trend = Counter()
    loans = {}
    prior = 0
    for row in rows:
        if owner and row["owner"] != owner:
            continue
        day, amount = row["date"], row["amount"]
        if previous <= day < start:
            prior += amount
        if not start <= day <= end:
            continue
        current.append(row)
        by_owner[row["owner"]] += amount
        counts[row["owner"]] += 1
        trend[day.strftime("%Y-%m" if length > 31 else "%Y-%m-%d")] += amount
        loans[row["loan"].pk] = row["loan"].principal

    for offset in range(length):
        day = start + timedelta(days=offset)
        trend.setdefault(day.strftime("%Y-%m" if length > 31 else "%Y-%m-%d"), 0)
    total = sum(by_owner.values())
    principal = sum(loans.values())
    return {
        "records": sorted(current, key=lambda r: (r["date"], r["loan"].pk, r["ref"]), reverse=True),
        "bars": [(names[k], counts[k], v) for k, v in by_owner.most_common()],
        "trend": sorted(trend.items()), "monthly": length > 31,
        "max_owner": max(by_owner.values(), default=0) or 1, "max_day": max(trend.values()) or 1,
        "total": total, "loan_count": len(loans), "principal": principal,
        "ratio": total * 100 / principal if principal else None,
        "previous": previous, "prior_end": start - timedelta(days=1),
        "prior": prior, "change": total - prior,
    }


@login_required
@never_cache
@require_GET
def recovery_stats(request):
    if not request.user.is_superuser:
        raise PermissionDenied
    today = timezone.localdate()
    names, rows = ledger()
    week = today - timedelta(days=6)
    params = request.GET.copy()
    params.pop("page", None)
    params.setdefault("start", week.isoformat())
    params.setdefault("end", today.isoformat())
    form = PeriodForm(params)
    form.fields["owner"].choices = [("", "전체")] + list(names.items())
    context = {
        "form": form, "query": params.urlencode(), "today": today,
        "presets": [("오늘", today), ("최근 7일", week), ("최근 30일", today - timedelta(days=29)),
                    ("이번 달", today.replace(day=1)), ("올해", today.replace(month=1, day=1))],
    }
    if form.is_valid():
        stats = summarize(rows, names, **form.cleaned_data)
        context["page"] = Paginator(stats.pop("records"), 20).get_page(request.GET.get("page"))
        context.update(stats)
    return render(request, "customers/statistics.html", context)
