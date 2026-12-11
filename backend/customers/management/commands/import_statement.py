import json
from datetime import date, datetime
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction
from django.utils import timezone

from customers.models import AccountStatement, Loan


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
        result[key] = sorted(unique.values(), key=lambda r: (r[day_key], r["id"]))
    if not result["charges"]:
        raise ValueError("약정 회차가 필요합니다.")
    return account.strip(), stamp, result


class Command(BaseCommand):
    help = "채권 전용 가상계좌의 검증된 전체 약정·확정 입금 스냅샷을 반영합니다."

    def add_arguments(self, parser):
        parser.add_argument("file")
        parser.add_argument("--loan", type=int, required=True)

    @transaction.atomic
    def handle(self, *args, **options):
        try:
            data = json.loads(Path(options["file"]).read_text(encoding="utf-8"))
            account, stamp, items = normalize(data)
            loan = Loan.objects.select_for_update().get(pk=options["loan"])
            previous = AccountStatement.objects.filter(loan=loan).first()
            old = {}
            if previous:
                old = {row["id"]: row for row in previous.deposits}
            for row in items["deposits"]:
                prior = old.get(row["id"])
                if prior and prior["posted"] == row["posted"]:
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
                    self.stdout.write("이미 반영한 자료입니다.")
                    return
            AccountStatement.objects.update_or_create(
                loan=loan, defaults={"account": account, "checked_at": stamp, **items}
            )
        except (ValueError, KeyError, TypeError, OSError, Loan.DoesNotExist, IntegrityError) as exc:
            raise CommandError(f"입금자료를 반영할 수 없습니다: {exc}") from exc
        self.stdout.write("입금자료를 반영했습니다.")
