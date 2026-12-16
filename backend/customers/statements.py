from datetime import date, datetime

from django.utils import timezone

from .models import AccountStatement


def owner_info(user):
    return [user.pk, user.get_full_name() or user.username] if user else [None, "미배정"]


def normalize(data):
    if data["complete"] is not True:
        raise ValueError("전체 대조가 완료된 자료만 등록할 수 있습니다.")
    account = data["account"]
    stamp = datetime.fromisoformat(data["checked_at"])
    if not isinstance(account, str) or not 0 < len(account.strip()) <= 80:
        raise ValueError("가상계좌 식별자를 확인하세요.")
    if timezone.is_naive(stamp) or stamp > timezone.now():
        raise ValueError("확인 시각에는 시간대를 포함하고 미래 시각은 제외하세요.")
    end = timezone.localdate(stamp)
    result = {}
    for key, day_key in [("charges", "due"), ("deposits", "posted")]:
        rows = data[key]
        if not isinstance(rows, list):
            raise ValueError("약정과 입금내역은 목록으로 입력하세요.")
        unique = {}
        for row in rows:
            ref = row["id"]
            amount = row["amount"]
            day = date.fromisoformat(row[day_key])
            if not isinstance(ref, str) or not ref.strip() or ref in unique:
                raise ValueError("회차 또는 거래 ID가 비어 있거나 중복됩니다.")
            if type(amount) is not int or amount <= 0:
                raise ValueError("금액은 양의 정수(원)여야 합니다.")
            if key == "deposits" and day > end:
                raise ValueError("확인 시점 이후의 입금입니다.")
            unique[ref] = {"id": ref, day_key: day.isoformat(), "amount": amount}
            if key == "deposits" and "posted_at" in row:
                moment = datetime.fromisoformat(row["posted_at"])
                if timezone.is_naive(moment) or timezone.localdate(moment) != day or moment > stamp:
                    raise ValueError("입금 시각의 시간대, 한국 기준 입금일과 자료 확인 시각을 확인하세요.")
                unique[ref]["posted_at"] = timezone.localtime(moment).isoformat()
            if key == "charges" and ("principal" in row or "interest" in row):
                parts = (row.get("principal"), row.get("interest"))
                if any(type(value) is not int or value < 0 for value in parts) or sum(parts) != amount:
                    raise ValueError("회차별 원금과 이자는 0 이상의 정수이며 합계가 약정금과 같아야 합니다.")
                unique[ref].update(principal=parts[0], interest=parts[1])
        result[key] = sorted(unique.values(), key=lambda r: (r[day_key], r["id"]))
    if not result["charges"]:
        raise ValueError("약정 회차가 필요합니다.")
    return account.strip(), stamp, result


def prepare_statement(loan, data, previous):
    account, stamp, items = normalize(data)
    if previous:
        prior_charges = {row["id"]: row for row in previous.charges}
        for row in items["charges"]:
            prior = prior_charges.get(row["id"])
            if prior and "principal" in prior and "principal" not in row and prior["amount"] == row["amount"]:
                row.update(principal=prior["principal"], interest=prior["interest"])
    old = {}
    if previous:
        old = {row["id"]: row for row in previous.deposits}
    for row in items["deposits"]:
        prior = old.get(row["id"])
        if prior and prior["posted"] == row["posted"]:
            if "posted_at" in prior:
                if row.get("posted_at", prior["posted_at"]) != prior["posted_at"]:
                    raise ValueError("기존 확정 입금 시각은 변경할 수 없습니다.")
                row["posted_at"] = prior["posted_at"]
            if "owners" in prior:
                row["owners"] = prior["owners"]
        else:
            row["owners"] = [owner_info(loan.primary_owner), owner_info(loan.secondary_owner)]
    if previous:
        if previous.account != account or previous.checked_at > stamp:
            raise ValueError("연결 계좌 또는 자료 순서를 확인하세요.")
        if previous.checked_at == stamp:
            if previous.charges != items["charges"] or previous.deposits != items["deposits"]:
                raise ValueError("같은 확인 시각의 내용이 다릅니다.")
            return previous, False
    return AccountStatement(loan=loan, account=account, checked_at=stamp, **items), True


def save_statement(statement):
    return AccountStatement.objects.update_or_create(
        loan=statement.loan,
        defaults={"account": statement.account, "checked_at": statement.checked_at,
                  "charges": statement.charges, "deposits": statement.deposits},
    )[0]
