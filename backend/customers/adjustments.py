from io import BytesIO
from pathlib import Path

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import OuterRef, Subquery
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_GET, require_POST

from .access import assigned_loans
from .forms import CaptureForm, Consultation, ScanForm
from .models import Adjustment, CaseScan, PlanReview
from .serializers import CaptureSerializer, ConsultationSerializer, ScanSerializer
from .plan_reader import extract_plan


def case_loan(request, pk, kind):
    if kind not in dict(Adjustment.TYPES):
        raise Http404
    return get_object_or_404(assigned_loans(request.user), pk=pk)


@login_required
@never_cache
@require_GET
def case_page(request, pk, kind):
    return render_case(request, case_loan(request, pk, kind), kind)


def render_case(request, loan, kind, *, consultation=None, capture=None, scan=None):
    case = Adjustment.objects.filter(loan=loan, kind=kind).first()
    consultation = consultation or Consultation(instance=case)
    capture = capture or CaptureForm()
    scan = scan or ScanForm()
    latest = PlanReview.objects.filter(scan_id=OuterRef("pk"))
    files = case.scans.filter(is_capture=False).defer("original").annotate(
        review_state=Subquery(latest.values("state")[:1]),
        review_id=Subquery(latest.values("pk")[:1]),
    ).order_by("-pk") if case else []
    return render(request, "customers/adjustment.html", {
        "loan": loan, "case": case, "types": Adjustment.TYPES, "kind": kind, "title": dict(Adjustment.TYPES)[kind],
        "consultation": consultation, "capture": capture, "scan": scan,
        "events": case.events.order_by("-event_date", "-pk") if case else [],
        "captures": case.scans.filter(is_capture=True).defer("original").order_by("-pk") if case else [],
        "files": files,
    })


@login_required
@never_cache
@require_POST
def save_reference(request, pk, kind):
    loan = case_loan(request, pk, kind)
    serializer = ConsultationSerializer(data=request.POST)
    if not serializer.is_valid():
        return render_case(request, loan, kind, consultation=serializer.form)
    with transaction.atomic():
        case, _ = Adjustment.objects.select_for_update().get_or_create(loan=loan, kind=kind)
        reference = serializer.validated_data["reference"]
        if case.reference != reference:
            if case.approved_review_id:
                messages.error(request, "사건번호 변경 전 관리자가 기존 변제정보 승인을 취소해 주세요.")
                return redirect("adjustment", pk=pk, kind=kind)
            case.reference = reference
            case.save(update_fields=["reference"])
    messages.success(request, "저장했습니다.")
    return redirect("adjustment", pk=pk, kind=kind)


@login_required
@never_cache
@require_POST
def save_capture(request, pk, kind):
    loan = case_loan(request, pk, kind)
    serializer = CaptureSerializer(data=request.POST, context={"files": request.FILES})
    if not serializer.is_valid():
        return render_case(request, loan, kind, capture=serializer.form)
    case, _ = Adjustment.objects.get_or_create(loan=loan, kind=kind)
    image = serializer.validated_data["image"]
    image.seek(0)
    CaseScan.objects.create(
        case=case, filename=Path(image.name).name[:255], original=image.read(),
        status="조회 결과 캡처", is_capture=True, case_reference=case.reference,
        receipt_date=serializer.validated_data["receipt_date"],
    )
    messages.success(request, "저장했습니다.")
    return redirect("adjustment", pk=pk, kind=kind)


@login_required
@never_cache
@require_POST
def save_scan(request, pk, kind):
    loan = case_loan(request, pk, kind)
    serializer = ScanSerializer(data=request.POST, context={"files": request.FILES})
    if not serializer.is_valid():
        return render_case(request, loan, kind, scan=serializer.form)
    file = serializer.validated_data["scan"]
    data = file.read()
    plan, status = {}, "원본 보관"
    if kind == "rehab":
        plan, status = extract_plan(data, data.startswith(b"%PDF-"))
    case, _ = Adjustment.objects.get_or_create(loan=loan, kind=kind)
    CaseScan.objects.create(case=case, case_reference=case.reference, filename=Path(file.name).name[:255], original=data, plan=plan, status=status)
    messages.success(request, "저장했습니다.")
    return redirect("adjustment", pk=pk, kind=kind)


@login_required
@never_cache
@xframe_options_sameorigin
def download(request, pk, doc):
    loan = get_object_or_404(assigned_loans(request.user), pk=pk)
    scan = get_object_or_404(CaseScan, case__loan=loan, pk=doc)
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
