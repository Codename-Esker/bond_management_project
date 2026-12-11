from pathlib import Path

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from io import BytesIO

from .models import Adjustment, CaseProgress, CaseScan
from .plan_reader import extract_plan
from .views import assigned_loans


class Consultation(forms.ModelForm):
    class Meta:
        model = Adjustment
        fields = ["reference"]


class CaptureForm(forms.Form):
    image = forms.ImageField(label="조회 결과 이미지", widget=forms.FileInput(attrs={"accept": "image/png,image/jpeg,image/webp"}))
    receipt_date = forms.DateField(label="접수일 (선택)", required=False, widget=forms.DateInput(attrs={"type": "date"}))

    def clean_image(self):
        file = self.cleaned_data["image"]
        if file.size > 10 * 1024 * 1024 or file.image.format not in ("PNG", "JPEG", "WEBP"):
            raise forms.ValidationError("10MB 이하의 PNG, JPG, WEBP 이미지를 선택하세요.")
        return file


class ScanForm(forms.Form):
    scan = forms.FileField(label="스캔 파일", widget=forms.ClearableFileInput(attrs={"accept": ".pdf,.png,.jpg,.jpeg"}))

    def clean_scan(self):
        file = self.cleaned_data["scan"]
        if file.size > 10 * 1024 * 1024:
            raise forms.ValidationError("10MB 이하 파일을 선택하세요.")
        head = file.read(8)
        file.seek(0)
        if not head.startswith((b"%PDF-", b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")):
            raise forms.ValidationError("PDF, JPG 또는 PNG 파일을 선택하세요.")
        return file


@login_required
@never_cache
def case_page(request, pk, kind):
    loan = get_object_or_404(assigned_loans(request.user), pk=pk)
    labels = dict(Adjustment.TYPES)
    if kind not in labels:
        raise Http404
    case = Adjustment.objects.filter(loan=loan, kind=kind).first()
    action = request.POST.get("action") if request.method == "POST" else None
    consultation = Consultation(request.POST if action == "note" else None, instance=case)
    capture = CaptureForm(request.POST if action == "capture" else None, request.FILES if action == "capture" else None)
    scan = ScanForm(request.POST if action == "scan" else None, request.FILES or None)
    forms_by_action = {"note": consultation, "capture": capture, "scan": scan}
    if action in forms_by_action and forms_by_action[action].is_valid():
        case, _ = Adjustment.objects.get_or_create(loan=loan, kind=kind)
        if action == "note":
            case.reference = consultation.cleaned_data["reference"]
            case.save(update_fields=["reference"])
        elif action == "capture":
            image = capture.cleaned_data["image"]
            image.seek(0)
            CaseScan.objects.create(case=case, filename=Path(image.name).name[:255], original=image.read(),
                status="조회 결과 캡처", is_capture=True, case_reference=case.reference,
                receipt_date=capture.cleaned_data["receipt_date"])
        else:
            file = scan.cleaned_data["scan"]
            data = file.read()
            plan, status = {}, "원본 보관"
            if kind == "rehab":
                plan, status = extract_plan(data, data.startswith(b"%PDF-"))
            CaseScan.objects.create(case=case, filename=Path(file.name).name[:255], original=data, plan=plan, status=status)
        messages.success(request, "저장했습니다.")
        return redirect("adjustment", pk=pk, kind=kind)
    return render(request, "customers/adjustment.html", {
        "loan": loan, "case": case, "types": Adjustment.TYPES, "kind": kind, "title": labels[kind],
        "consultation": consultation, "capture": capture, "scan": scan,
        "events": case.events.order_by("-event_date", "-pk") if case else [],
        "captures": case.scans.filter(is_capture=True).defer("original").order_by("-pk") if case else [],
        "files": case.scans.filter(is_capture=False).defer("original").order_by("-pk") if case else [],
    })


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
