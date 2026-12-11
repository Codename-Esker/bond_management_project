from datetime import date

from .collections_rules import overdue_status
from .models import AccountStatement


def daily_recovery(today, employees):
    day = today.isoformat()
    totals = {w.pk: [w.get_full_name() or w.username, 0] for w in employees}
    records = []
    grand_total = normalized = 0
    statements = AccountStatement.objects.filter(checked_at__date=today).select_related("loan__customer")
    for statement in statements:
        deposits = statement.deposits
        received = [row for row in deposits if row["posted"] == day]
        if not received:
            continue
        loan = statement.loan
        # 현재 연체가 시작된 회차까지만 오래된 순서로 합산합니다.
        overdue = sum(c["amount"] for c in statement.charges
                      if overdue_status(date.fromisoformat(c["due"]), today, 1)[0] > 0)
        before = sum(row["amount"] for row in deposits if row["posted"] < day)
        amount = sum(row["amount"] for row in received)
        if before < overdue <= before + amount:
            status = "정상화"
            normalized += 1
        elif before + amount < overdue:
            status = "연체 잔여"
        else:
            status = "정상"
        for row in received:
            primary, secondary = row.get("owners", [["unknown", "과거 담당 미기록"], [None, "과거 담당 미기록"]])
            key, label = primary
            totals.setdefault(key, [label, 0])[1] += row["amount"]
            records.append((loan, row, label, secondary[1], status))
        grand_total += amount
    bars = sorted(totals.values(), key=lambda item: (-item[1], item[0]))
    return {"date": today, "records": records, "bars": bars, "max": max([1]+[n for _, n in bars]),
            "total": grand_total, "normalized": normalized}
