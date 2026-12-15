from datetime import date, timedelta
from functools import lru_cache

import holidays
from django.utils import timezone


@lru_cache(maxsize=128)
def closed_dates(year):
    return frozenset(holidays.KR(years=year, observed=True))


def is_business_day(day):
    return day.weekday() < 5 and day not in closed_dates(day.year)


def first_overdue_day(due):
    first_day = due + timedelta(days=1)
    if not is_business_day(due):
        while not is_business_day(first_day):
            first_day += timedelta(days=1)
    return first_day


def overdue_charges(charges, today):
    return sum(
        row["amount"] for row in charges
        if first_overdue_day(date.fromisoformat(row["due"])) <= today
    )


def notice_for_days(days):
    if days is None or days < 7:
        return None
    if days >= 21:
        return "기한이익상실 통지서"
    if days >= 15:
        return "내용증명"
    return "독촉장"


def overdue_status(unpaid_due, today, balance):
    if balance == 0:
        return 0, "상환 완료"
    if unpaid_due is None:
        return None, "미납일 미등록"
    if today <= unpaid_due:
        return 0, "납입 예정"

    first_day = first_overdue_day(unpaid_due)
    if today < first_day:
        return 0, "연체 시작 전"

    days = (today - first_day).days + 1
    notice = notice_for_days(days)
    if not notice:
        return days, "초기 연체"

    # 법조치 검토는 기존 60영업일 규칙을 별도로 적용합니다.
    if days >= 60:
        business_days = 0
        for offset in range(days):
            if is_business_day(first_day + timedelta(days=offset)):
                business_days += 1
                if business_days == 60:
                    return days, f"{notice} 검토 · 법조치 검토"
    return days, f"{notice} 검토"


def allocate_payments(statement, as_of):
    """기준일까지 도래한 약정에 오래된 회차부터 입금액을 배분합니다."""
    available = sum(row["amount"] for row in statement.deposits)
    for charge in statement.charges:
        due = date.fromisoformat(charge["due"])
        if due > as_of:
            break
        paid = min(available, charge["amount"])
        available -= paid
        yield charge, due, paid


def payment_status(loan, today):
    if loan.balance == 0:
        return 0, "상환 완료"
    statement = getattr(loan, "statement", None)
    if statement is None or timezone.localdate(statement.checked_at) != today:
        return None, "입금 확인 대기"

    for charge, due, paid in allocate_payments(statement, today):
        if paid < charge["amount"]:
            if due == today:
                return 0, "오늘 납입 예정"
            return overdue_status(due, today, loan.balance)
    return 0, "미납 없음"
