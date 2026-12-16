from collections import Counter

from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Prefetch, Q
from django.http import HttpResponseBadRequest
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .access import assigned_loans
from .models import CollectionEntry
from .promise_status import evaluate, promise_queryset


TABS = {
    "work": "오늘 할 일", "today": "오늘 약속", "missed": "미이행",
    "partial": "기한 지난 부분이행", "check": "확인 필요",
    "next": "예정", "done": "이행 완료", "all": "전체",
}


def categories(entry, progress, today):
    if progress["state"] == "약속이행":
        return {"all", "done"}
    tags = {"all"}
    if entry.promise_date == today:
        tags.add("today")
    if progress["uncertain"]:
        tags.add("check")
    elif entry.promise_date < today:
        tags.add("partial" if progress["paid"] else "missed")
    elif entry.promise_date > today:
        tags.add("next")
    if "next" not in tags:
        tags.add("work")
    return tags


@login_required
@never_cache
@require_GET
def promise_board(request):
    today = timezone.localdate()
    tab = request.GET.get("tab", "work")
    owner = request.GET.get("owner", "")
    loans = assigned_loans(request.user)
    if tab not in TABS:
        return HttpResponseBadRequest("조회 구분을 확인하세요.")
    if request.user.is_superuser:
        workers = get_user_model().objects.filter(
            Q(pk__in=loans.values("primary_owner_id")) | Q(pk__in=loans.values("secondary_owner_id"))
        ).order_by("first_name", "username")
        choices = [(str(w.pk), w.get_full_name() or w.username) for w in workers]
        choices.append(("none", "담당자 미배정"))
    else:
        choices = [("primary", "정담당"), ("secondary", "부담당")]
    if owner and owner not in dict(choices):
        return HttpResponseBadRequest("담당 범위를 확인하세요.")
    if owner == "none":
        loans = loans.filter(primary_owner=None, secondary_owner=None)
    elif owner in ("primary", "secondary"):
        loans = loans.filter(**{owner + "_owner": request.user})
    elif owner:
        loans = loans.filter(Q(primary_owner_id=owner) | Q(secondary_owner_id=owner))

    promises = promise_queryset(CollectionEntry.objects.all())
    loans = loans.filter(pk__in=promises.order_by().values("loan_id")).select_related(
        "primary_owner", "secondary_owner", "statement"
    ).defer("statement__charges").prefetch_related(
        Prefetch("collection_entries", queryset=promises, to_attr="promises")
    )
    rows, counts = [], Counter()
    for loan in loans.iterator(chunk_size=250):
        # 입금 배분을 먼저 완료한 뒤 목록을 필터링한다.
        progress = evaluate(loan.promises, getattr(loan, "statement", None), today)
        for item in loan.promises:
            info = progress[item.pk]
            tags = categories(item, info, today)
            counts.update(tags)
            if tab not in tags:
                continue
            item.progress = info
            item.days = (today - item.promise_date).days
            item.tone = {"약속이행":"done", "미이행":"missed", "부분이행":"partial",
                         "확인 필요":"check"}.get(info["state"], "waiting")
            rows.append(item)
    rows.sort(key=lambda p: (p.promise_date, p.pk), reverse=tab == "done")
    return render(request, "customers/promise_board.html", {
        "today": today, "tab": tab, "title": TABS[tab], "owner": owner, "choices": choices,
        "tabs": [(key, label, counts[key]) for key, label in TABS.items()],
        "people": len({item.loan.customer_id for item in rows}),
        "total": sum(item.promise_amount for item in rows),
        "page": Paginator(rows, 25).get_page(request.GET.get("page")),
    })
