"""빈 PostgreSQL에 읽기 전용 SQLite 스냅샷을 한 번만 이전합니다."""
from itertools import zip_longest

from django.apps import apps
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.core.management.color import no_style
from django.db import connection, connections, transaction
from django.db.migrations.executor import MigrationExecutor


def rows(model, alias):
    return model._base_manager.using(alias).order_by("pk").iterator(chunk_size=8)


def values(row):
    return tuple(field.value_from_object(row) for field in row._meta.local_concrete_fields)


class Command(BaseCommand):
    help = "빈 PostgreSQL 전용 · SQLite 백업을 복사하고 전체 필드 검증"

    def handle(self, **options):
        if connection.vendor != "postgresql" or "source" not in connections:
            raise CommandError("pg-init 명령으로 실행하세요.")
        source = connections["source"]
        with source.cursor() as cur:
            cur.execute("PRAGMA integrity_check")
            if cur.fetchall() != [("ok",)]:
                raise CommandError("SQLite 무결성 검사 실패")
            cur.execute("PRAGMA foreign_key_check")
            if cur.fetchone():
                raise CommandError("SQLite 참조 관계 오류")
        executor = MigrationExecutor(source)
        if executor.migration_plan(executor.loader.graph.leaf_nodes()):
            raise CommandError("SQLite에 미적용 마이그레이션이 있습니다.")
        models = [m for m in apps.get_models(include_auto_created=True)
                  if m._meta.managed and not m._meta.proxy and m._meta.label != "sessions.Session"]
        expected = {m._meta.db_table for m in models} | {"django_session", "django_migrations"}
        if set(source.introspection.table_names()) != expected:
            raise CommandError("SQLite 테이블 구성이 예상과 달라 중단했습니다.")
        try:
            self.transfer(models)
        except CommandError:
            raise
        except Exception as exc:
            raise CommandError(f"이전 중단 · {type(exc).__name__} · 대상 DB 변경 취소") from None
        self.stdout.write("전체 필드 및 서류 원본 일치 · PostgreSQL 이전 완료")

    @transaction.atomic
    def transfer(self, models):
        if connection.introspection.table_names():
            raise CommandError("대상 DB가 비어 있지 않아 덮어쓰지 않았습니다.")
        call_command("migrate", interactive=False, verbosity=0)
        with connection.cursor() as cur:
            # 이번 트랜잭션에서 Django가 자동 생성한 권한과 콘텐츠 유형만 초기화합니다.
            cur.execute("SET CONSTRAINTS ALL DEFERRED")
            cur.execute("DELETE FROM auth_permission")
            cur.execute("DELETE FROM django_content_type")
            for model in models:
                for obj in rows(model, "source"):
                    obj.save_base(raw=True, using="default", force_insert=True)
            cur.execute("SET CONSTRAINTS ALL IMMEDIATE")
            for sql in connection.ops.sequence_reset_sql(no_style(), models):
                cur.execute(sql)
        for model in models:
            count = 0
            pairs = zip_longest(rows(model, "source"), rows(model, "default"))
            for old, new in pairs:
                if old is None or new is None or values(old) != values(new):
                    raise CommandError(f"{model._meta.label} 불일치 · 이전 취소")
                count += 1
            self.stdout.write(f"{model._meta.label} · {count}건 일치")
