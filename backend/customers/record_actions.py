from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.forms.models import model_to_dict
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from .access import assigned_loans
from .privacy import mask_phone
from .desk_tools import AssetForm, LienForm, PriceForm, asset_type
from .models import MarketPrice, VehicleLien


class CallForm(forms.Form):
    body = forms.CharField(label="통화내용", max_length=2000, widget=forms.Textarea(attrs={"rows": 6}))


def find_record(loan, kind, record_id):
    if kind == "call":
        note = get_object_or_404(loan.calls, pk=record_id)
        return note, None, "상담내역"
    vehicle = asset_type(loan) == "vehicle"
    if not asset_type(loan):
        raise Http404
    assets = loan.assets.filter(kind=asset_type(loan)).defer("registration")
    if kind == "asset":
        asset = get_object_or_404(assets, pk=record_id)
        return asset, asset, "차량정보" if vehicle else "부동산정보"
    if kind == "registration" and vehicle:
        asset = get_object_or_404(assets.exclude(extension=""), pk=record_id)
        return asset, asset, "차량등록증"
    if kind == "price":
        price = get_object_or_404(MarketPrice, pk=record_id, asset__in=assets)
        return price, price.asset, "시세 자료"
    if kind == "lien" and vehicle:
        lien = get_object_or_404(VehicleLien, pk=record_id, asset__in=assets)
        return lien, lien.asset, "차량 담보채권"
    raise Http404


def edit_form(kind, record, asset, data):
    if kind == "call":
        return CallForm(data, initial={"body": record.body})
    if kind == "lien":
        return LienForm(data, instance=record)
    form_class = AssetForm if kind == "asset" else PriceForm
    form = form_class(asset.kind == "vehicle", data, initial=model_to_dict(record))
    if form.is_valid():
        if kind == "asset" and asset.loan.assets.filter(
            kind=asset.kind, identifier=form.cleaned_data["identifier"]
        ).exclude(pk=record.pk).exists():
            form.add_error("identifier", "이미 등록된 담보입니다.")
        if kind == "price" and asset.prices.filter(**form.cleaned_data).exclude(pk=record.pk).exists():
            form.add_error("reference", "동일한 시세 자료가 있습니다.")
    return form


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def record_action(request, pk, kind, record_id, action):
    if action not in ("edit", "delete") or (kind == "registration" and action == "edit"):
        raise Http404
    deleting = action == "delete"
    if deleting and not request.user.is_superuser:
        raise PermissionDenied
    loan = get_object_or_404(assigned_loans(request.user), pk=pk)
    record, asset, title = find_record(loan, kind, record_id)
    if asset:
        base = reverse("collateral", args=[pk])
        back = f"{base}?asset={asset.pk}"
    else:
        back = reverse("loan_detail", args=[pk]) + "#calls"

    form = None
    if deleting:
        if request.method == "POST":
            if request.POST.get("confirm") != "yes":
                return HttpResponseBadRequest("삭제 확인이 필요합니다.")
            if kind == "registration":
                asset.registration = b""
                asset.extension = ""
                asset.save(update_fields=["registration", "extension"])
            else:
                record.delete()
                if kind == "asset":
                    back = base
            messages.success(request, f"{title} 삭제 완료")
            return redirect(back)
    else:
        form = edit_form(kind, record, asset, request.POST if request.method == "POST" else None)
        if form.is_valid():
            for field, value in form.cleaned_data.items():
                setattr(record, field, value)
            record.save(update_fields=list(form.cleaned_data))
            messages.success(request, f"{title} 수정 완료")
            return redirect(back)
    return render(request, "customers/record_action.html", {
        "loan": loan, "record": record, "asset": asset, "title": title,
        "masked_receiver": mask_phone(record.receiver) if kind == "call" else "",
        "kind": kind, "deleting": deleting, "form": form, "back": back,
    })
