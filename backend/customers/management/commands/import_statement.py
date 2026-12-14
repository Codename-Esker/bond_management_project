import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction

from customers.models import AccountStatement, Loan
from customers.statements import prepare_statement, save_statement


class Command(BaseCommand):
    help = "채권 전용 가상계좌의 검증된 전체 약정·확정 입금 스냅샷을 반영합니다."

    def add_arguments(self, parser):
        parser.add_argument("file")
        parser.add_argument("--loan", type=int, required=True)

    @transaction.atomic
    def handle(self, *args, **options):
        try:
            data = json.loads(Path(options["file"]).read_text(encoding="utf-8"))
            loan = Loan.objects.select_for_update().get(pk=options["loan"])
            previous = AccountStatement.objects.filter(loan=loan).first()
            statement, changed = prepare_statement(loan, data, previous)
            if not changed:
                self.stdout.write("이미 반영한 자료입니다.")
                return
            save_statement(statement)
        except (ValueError, KeyError, TypeError, OSError, Loan.DoesNotExist, IntegrityError) as exc:
            raise CommandError(f"입금자료를 반영할 수 없습니다: {exc}") from exc
        self.stdout.write("입금자료를 반영했습니다.")
