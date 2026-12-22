"""고정된 프로세스 지표만 제공한다. 고객 정보와 DB를 조회하지 않는다."""
from time import process_time

from django.http import HttpResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET


@never_cache
@require_GET
def metrics(request):
    body = (
        "# HELP bond_process_cpu_seconds_total CPU seconds used by this server process.\n"
        "# TYPE bond_process_cpu_seconds_total counter\n"
        f"bond_process_cpu_seconds_total {process_time():.6f}\n"
    )
    return HttpResponse(body, content_type="text/plain; version=0.0.4; charset=utf-8")
