"""확정 입금자료를 바탕으로 납입 약속별 기한 내 이행액을 조회할 때 계산한다."""
from datetime import date, datetime

from django.utils import timezone


def allocate(promises, deposits, include_unknown):
    """등록 순서대로 잔여 금액만 배분한다. 만료된 약속에는 추가 배분하지 않는다."""
    paid = {p.pk: 0 for p in promises}
    for day, stamp, amount in deposits:
        for p in promises:
            if p.promise_date < day:
                continue
            if stamp is not None:
                if stamp < p.created_at:
                    break
            else:
                start = timezone.localdate(p.created_at)
                if start > day or (start == day and not include_unknown):
                    break
            used = min(amount, p.promise_amount - paid[p.pk])
            paid[p.pk] += used
            amount -= used
            if not amount:
                break
    return paid


def evaluate(promises, statement, today):
    promises = sorted(promises, key=lambda p: (p.created_at, p.pk))
    if not promises:
        return {}
    checked = statement.checked_at if statement else None
    as_of = timezone.localdate(checked) if checked else None
    rows = []
    for row in statement.deposits if statement else ():
        day = date.fromisoformat(row["posted"])
        if day <= min(as_of, today):
            stamp = datetime.fromisoformat(row["posted_at"]) if row.get("posted_at") else None
            rows.append((day, stamp, row["amount"]))
    rows.sort(key=lambda item: (item[0], item[1] is not None, item[1]))
    # 같은 날 시각이 없는 입금을 등록 전/후 양쪽으로 계산한다.
    low = allocate(promises, rows, False)
    high = allocate(promises, rows, True)
    results = {}
    for p in promises:
        paid = low[p.pk]
        remaining = p.promise_amount - paid
        note = ""
        if not remaining:
            state = "약속이행"
        elif low[p.pk] != high[p.pk]:
            state, note = "확인 필요", "등록 당일 입금 시각 미확인"
        elif today > p.promise_date and (not as_of or as_of <= p.promise_date):
            state, note = "확인 필요", "약속일 종료 후 입금자료 필요"
        elif paid:
            state = "부분이행"
        elif today > p.promise_date:
            state = "미이행"
        else:
            state = "약속대기"
        if not note and state in ("부분이행", "약속대기"):
            if not checked:
                note = "입금자료 미등록"
            elif as_of < today or checked < p.created_at:
                note = "입금자료 갱신 필요"
        results[p.pk] = {"state": state, "paid": paid, "remaining": remaining,
                         "note": note, "checked": checked, "uncertain": state == "확인 필요"}
    return results


def promise_queryset(entries):
    return entries.filter(
        result="납입 약속", promise_date__isnull=False, promise_amount__gt=0
    ).only("pk", "loan_id", "created_at", "promise_date", "promise_amount")


def promise_entries(loan):
    return promise_queryset(loan.collection_entries)


def for_loan(loan):
    return evaluate(promise_entries(loan), getattr(loan, "statement", None), timezone.localdate())


def preview_changes(loan, old, candidate):
    entries = list(promise_entries(loan))
    today = timezone.localdate()
    before = evaluate(entries, old, today)
    after = evaluate(entries, candidate, today)
    changes = []
    for entry in entries:
        prior, updated = before[entry.pk], after[entry.pk]
        if any(prior[k] != updated[k] for k in ("state", "paid", "note")):
            changes.append((entry, prior, updated))
    return changes
