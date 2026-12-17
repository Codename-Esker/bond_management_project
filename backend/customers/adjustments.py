import subprocess
from time import perf_counter
from io import BytesIO
from pathlib import Path

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import OuterRef, Subquery
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from PIL import Image
from django.views.decorators.cache import never_cache
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_GET, require_POST

from .access import assigned_loans
from .forms import Consultation, ScanForm
from .models import Adjustment, CaseScan, PlanReview
from .job_log import job_id, log, trace_job
from .serializers import CaptureSerializer, ConsultationSerializer, ScanSerializer
from .plan_reader import read_document
from .case_summary import summarize
from .auto_compare import check_upload, MATCH
from .recovery_ocr import retry_if_incomplete, period_line, repair_period


def case_loan(request, pk, kind):
    if kind not in dict(Adjustment.TYPES):
        raise Http404
    return get_object_or_404(assigned_loans(request.user), pk=pk)


@login_required
@never_cache
@require_GET
def case_page(request, pk, kind):
    return render_case(request, case_loan(request, pk, kind), kind)


def render_case(request, loan, kind, *, consultation=None, scan=None):
    case = Adjustment.objects.filter(loan=loan, kind=kind).first()
    consultation = consultation or Consultation(instance=case)
    consultation.fields["reference"].required = True
    consultation.fields["reference"].label = "접수번호" if kind == "recovery" else "사건번호"
    scan = scan or ScanForm()
    latest = PlanReview.objects.filter(scan_id=OuterRef("pk"))
    files = case.scans.exclude(original=b"").defer("original").annotate(
        review_state=Subquery(latest.values("state")[:1]),
        review_id=Subquery(latest.values("pk")[:1]),
    ).order_by("-pk")[:1] if case else []
    return render(request, "customers/adjustment.html", {
        "loan": loan, "case": case, "types": Adjustment.TYPES, "kind": kind, "title": dict(Adjustment.TYPES)[kind],
        "consultation": consultation, "scan": scan,
        "events": case.events.order_by("-event_date", "-pk") if case else [],
        "files": files,
    })


@login_required
@never_cache
@require_POST
def save_reference(request, pk, kind):
    loan = case_loan(request, pk, kind)
    serializer = ConsultationSerializer(data=request.POST)
    if not serializer.is_valid() or not serializer.validated_data["reference"]:
        if not serializer.form.errors:
            serializer.form.add_error("reference", "번호를 입력해 주세요.")
        return render_case(request, loan, kind, consultation=serializer.form)
    with transaction.atomic():
        case, _ = Adjustment.objects.select_for_update().get_or_create(loan=loan, kind=kind)
        reference = serializer.validated_data["reference"]
        if case.reference != reference:
            if case.approved_review_id:
                messages.error(request, "사건번호 변경 전 관리자가 기존 변제정보 승인을 취소해 주세요.")
                return redirect("adjustment", pk=pk, kind=kind)
            if reference:
                case.events.create(event_date=timezone.localdate(), detail=f"번호 등록 · {reference}")
            case.reference = reference
            case.save(update_fields=["reference"])
    messages.success(request, "저장했습니다.")
    return redirect("adjustment", pk=pk, kind=kind)


@login_required
@never_cache
@require_POST
def save_capture(request, pk, kind):
    # 이전 캡처 전용 경로에서는 중복 저장하지 않는다.
    case_loan(request, pk, kind)
    serializer = CaptureSerializer(data=request.POST, context={"files": request.FILES})
    if serializer.is_valid():
        messages.info(request, "통합 파일 등록에서 이미지를 선택해 주세요.")
    else:
        messages.warning(request, "이미지와 접수일을 확인하고 통합 파일 등록을 이용해 주세요.")
    return redirect("adjustment", pk=pk, kind=kind)


@login_required
@never_cache
@require_POST
@trace_job
def save_scan(request, pk, kind):
    loan = case_loan(request, pk, kind)
    serializer = ScanSerializer(data=request.POST, context={"files": request.FILES})
    if not serializer.is_valid():
        log.warning("scan_rejected job_id=%s", job_id.get())
        return render_case(request, loan, kind, scan=serializer.form)
    file = serializer.validated_data["scan"]
    data = file.read()
    target = redirect("adjustment", pk=pk, kind=kind)
    case = Adjustment.objects.filter(loan=loan, kind=kind).first()
    current = case.scans.exclude(original=b"").order_by("-pk").first() if case else None
    previous_id = current.pk if current else None
    reference = case.reference if case else ""
    if request.POST.get("previous", "") != (str(previous_id) if current else ""):
        messages.error(request, "파일이 변경되었습니다. 최신 내용을 확인한 뒤 다시 선택하세요.")
        return target
    if current and reference and current.case_reference and current.case_reference != reference:
        if bytes(current.original) == data:
            messages.error(request, "다른 번호로 등록한 파일입니다. 해당 사건의 원본을 선택하세요.")
            return target
    same = current is not None and bytes(current.original) == data and not current.is_capture
    if same and current.status.startswith(MATCH):
        messages.info(request, "이미 등록된 동일한 파일입니다. 중복 저장하지 않았습니다.")
        return target
    key = job_id.get()
    start = perf_counter()
    log.info("document_read_start job_id=%s", key)
    period_source = ""
    try:
        text = read_document(data, data.startswith(b"%PDF-"))
        if kind == "recovery" and not data.startswith(b"%PDF-"):
            period_line(text)
            text = retry_if_incomplete(data, text)
            text, period_source = repair_period(
                data, text, request.POST.get("period", ""), request.POST.get("period_checked") == "on",
            )
        number, plan, status = summarize(text, kind)
        log.info("document_read_done job_id=%s duration_ms=%.1f", key, (perf_counter() - start) * 1000)
    except ValueError as error:
        log.warning("document_rejected job_id=%s", key)
        messages.error(request, f"{error} 등록하지 않았습니다.")
        return target
    except (OSError, subprocess.SubprocessError, TypeError, Image.DecompressionBombError):
        log.error("document_read_failed job_id=%s", key)
        messages.error(request, "등록 실패 · 파일 상태와 한국어 OCR 설치를 확인하세요.")
        return target
    if number and reference and number != "".join(reference.split()):
        messages.error(request, "등록 번호와 다른 문서입니다. 기존 정보를 유지합니다.")
        return target
    matched, reason = check_upload(text, kind, number, plan, status)
    if period_source:
        reason = f"{reason} · 상환기간 {period_source}"
    log.info("document_check job_id=%s matched=%s", key, matched)
    if not matched and current:
        log.warning("replacement_held job_id=%s", key)
        messages.warning(request, f"교체 보류 · {file.name} · {reason} / 기존 파일과 승인값을 유지했습니다.")
        return target

    # 모델 추론 중에는 DB 잠금을 잡지 않는다. 저장 직전에 권한·사건·파일을 재확인한다.
    with transaction.atomic():
        loan = case_loan(request, pk, kind)
        locked, _ = Adjustment.objects.select_for_update().get_or_create(loan=loan, kind=kind)
        previous = locked.scans.exclude(original=b"")
        latest = previous.order_by("-pk").values_list("pk", flat=True).first()
        if (latest != previous_id or locked.reference != reference
                or (case and locked.pk != case.pk)):
            messages.error(request, "분석 중 등록 내용이 변경되어 저장하지 않았습니다.")
            return target
        if matched and not locked.reference:
            locked.reference = number
            locked.save(update_fields=["reference"])
        if same:
            current.status, current.plan, current.case_reference = reason, plan, number
            current.save(update_fields=["status", "plan", "case_reference"])
            messages.success(request, "동일 원본 재비교 완료 · 중복 저장하지 않았습니다.")
            return target
        if matched:
            previous.filter(reviews__isnull=True).delete()
            previous.update(original=b"", status="원본 교체됨")
            if current:
                messages.success(request, f"교체 완료 · {current.filename} → {file.name} / {reason}")
            else:
                messages.success(request, f"{reason} · 등록했습니다. 원본을 확인하세요.")
        else:
            reason = "담당자 확인 필요 · " + reason
            messages.warning(request, reason + " · 최초 원본과 인식 후보만 보관했습니다.")
        locked.scans.create(case_reference=number, filename=Path(file.name).name[:255],
                            original=data, plan=plan, status=reason[:150])
    log.info("document_saved job_id=%s verified=%s", key, matched)
    return target


@login_required
@never_cache
@xframe_options_sameorigin
def download(request, pk, doc):
    loan = get_object_or_404(assigned_loans(request.user), pk=pk)
    scan = get_object_or_404(CaseScan.objects.exclude(original=b""), case__loan=loan, pk=doc)
    data = bytes(scan.original)
    mime = "application/octet-stream"
    if data.startswith(b"%PDF-"):
        mime = "application/pdf"
    elif data.startswith(b"\x89PNG\r\n\x1a\n"):
        mime = "image/png"
    elif data.startswith(b"\xff\xd8\xff"):
        mime = "image/jpeg"
    elif data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        mime = "image/webp"
    inline = request.GET.get("view") == "1" and mime != "application/octet-stream"
    return FileResponse(BytesIO(data), as_attachment=not inline, filename=scan.filename, content_type=mime)
