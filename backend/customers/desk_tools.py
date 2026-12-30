import os
import re
from datetime import timedelta
from statistics import median

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from .apartment import ApartmentQuery, lookup
from .access import assigned_loans
from .collection_log import EntryForm
from .promise_status import for_loan
from .forms import ScanForm
from .privacy import mask_phone
from .models import AccountStatement, CallNote, VehicleLien


def asset_type(loan):
    name = loan.name.replace(" ", "")
    if any(word in name for word in ("자동차담보", "차량담보", "차담대")):
        return "vehicle"
    if any(word in name for word in ("주택담보", "부동산담보", "주담대")):
        return "property"
    return ""


def phone_line(user):
    return os.getenv(f"BOND_PHONE_{user.pk}", os.getenv("BOND_OFFICE_PHONE", ""))[:32]


def promise_note(pk):
    return f"전화 상담 #{pk} 등록 시 확인한 납입 약속"


def receiver_token(user, loan):
    snapshot = f"{user.pk}:{loan.pk}:{loan.customer_id}:{loan.customer.phone}"
    return salted_hmac("customers.call.receiver", snapshot, algorithm="sha256").hexdigest()


def dial_number(customer):
    phone = customer.phone.replace("-", "").strip()
    return phone if re.fullmatch(r"010[0-9]{8}", phone) else ""


def call_context(request, loan, page=None):
    calls = Paginator(loan.calls.all(), 5).get_page(page or request.GET.get("calls"))
    # STEP 25에서 자동 생성한 상담 번호로만 연결한다. 메모에서 금액을 다시 추정하지 않는다.
    linked = {promise_note(call.pk): call for call in calls}
    entries = loan.collection_entries.filter(channel="전화", result="납입 약속", note__in=linked)
    statuses = for_loan(loan) if entries else {}
    for entry in entries:
        call = linked[entry.note]
        if call.author_id == entry.author_id:
            entry.progress = statuses.get(entry.pk)
            call.promise = entry
    for call in calls:
        call.masked_receiver = mask_phone(call.receiver)
    return {
        "asset_type": asset_type(loan),
        "caller": phone_line(request.user),
        "can_dial": bool(dial_number(loan.customer)),
        "masked_phone": mask_phone(loan.customer.phone),
        "receiver_token": receiver_token(request.user, loan),
        "calls": calls,
    }


@login_required
@never_cache
@require_POST
@transaction.atomic
def add_call(request, pk):
    loan = get_object_or_404(assigned_loans(request.user).select_for_update(), pk=pk)
    body = request.POST.get("body", "").strip()
    if not 1 <= len(body) <= 2000:
        messages.error(request, "통화내용을 1~2,000자로 입력해 주세요.")
    elif not constant_time_compare(request.POST.get("receiver_token", ""), receiver_token(request.user, loan)):
        messages.error(request, "휴대폰번호가 변경되어 저장하지 않았습니다. 번호를 다시 확인하세요.")
    else:
        promise = None
        if request.POST.get("confirm_promise") == "on":
            form = EntryForm({
                "channel": "전화", "result": "납입 약속", "note": "상담 등록 시 담당자가 확인한 납입 약속",
                "promise_date": request.POST.get("promise_date"),
                "promise_amount": request.POST.get("promise_amount"),
            })
            if not form.is_valid():
                from .views import desk_loans, render_loan_detail
                messages.error(request, "저장하지 않았습니다. 약속일과 금액을 확인해 주세요.")
                return render_loan_detail(request, *desk_loans(request, pk), action="retry_call")
            promise = form.save(commit=False)
            promise.loan, promise.author = loan, request.user
        call = CallNote.objects.create(
            loan=loan, author=request.user, agent=request.user.get_full_name() or request.user.username,
            caller=phone_line(request.user), receiver=loan.customer.phone, body=body,
        )
        if promise:
            promise.note = promise_note(call.pk)
            promise.save()
            messages.success(request, f"상담과 납입 약속을 등록했습니다. {promise.promise_date} · {promise.promise_amount:,}원")
        else:
            messages.success(request, "상담을 등록했습니다.")
        if request.headers.get("X-Call-Form") == "1":
            return render(request, "customers/calls.html", {
                "loan": loan, **call_context(request, loan, 1), "saved": True,
            })
    return redirect(reverse("loan_detail", args=[pk]) + "#calls")


@login_required
@never_cache
@require_GET
def receipts(request, pk):
    visible = assigned_loans(request.user)
    current = get_object_or_404(visible, pk=pk)
    today = timezone.localdate()
    day = today.isoformat()
    rows = []
    total = count = principal = 0
    statements = AccountStatement.objects.filter(
        loan__in=visible, checked_at__date=today,
    ).select_related("loan__customer").order_by("loan__customer__member_number")
    for statement in statements:
        amounts = [r["amount"] for r in statement.deposits if r["posted"] == day]
        if not amounts:
            continue
        loan = statement.loan
        amount = sum(amounts)
        rows.append((loan, len(amounts), amount))
        principal += loan.principal
        total += amount
        count += len(amounts)
    return render(request, "customers/receipts.html", {
        "loan": current, "today": today, "rows": rows, "count": count, "total": total,
        "principal": principal, "ratio": total * 100 / principal if principal else None,
    })


class AssetForm(forms.Form):
    identifier = forms.CharField(max_length=200)
    description = forms.CharField(max_length=160)

    def __init__(self, vehicle, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["identifier"].label = "차량번호" if vehicle else "부동산 주소 · 동호수"
        self.fields["description"].label = "차종 · 연식 · 주행거리" if vehicle else "건물명 · 유형 · 면적"


class PriceForm(forms.Form):
    source = forms.ChoiceField(label="비교 출처")
    day = forms.DateField(label="시세 기준일 또는 계약일", initial=timezone.localdate, widget=forms.DateInput(attrs={"type": "date"}))
    amount = forms.IntegerField(label="금액(원)", min_value=1, max_value=10**15)
    reference = forms.CharField(label="매물 구분 또는 자료 출처", max_length=200, required=False)

    def __init__(self, vehicle, *args, **kwargs):
        super().__init__(*args, **kwargs)
        sources = ("엔카", "케이카", "기타 매물") if vehicle else ("KB시세", "실거래가")
        self.fields["source"].choices = [(s, s) for s in sources]

    def clean_day(self):
        day = self.cleaned_data["day"]
        if day > timezone.localdate():
            raise forms.ValidationError("미래 날짜는 사용할 수 없습니다.")
        return day


class ListingForm(forms.Form):
    source = forms.ChoiceField(label="매물 출처", choices=[(s, s) for s in ("엔카", "케이카", "기타 매물")])
    listings = forms.CharField(label="오늘 확인한 매물 · 한 줄에 한 건", max_length=10000,
        widget=forms.Textarea(attrs={"rows": 4, "placeholder": "매물 A 2,350만원\n매물 B 2,500만원"}))

    def clean_listings(self):
        rows = []
        for line in self.cleaned_data["listings"].splitlines():
            if not line.strip():
                continue
            matches = re.findall(r"(?<![0-9.,])([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)\s*만\s*원", line)
            if "억" in line or len(matches) != 1 or len(line) > 200 or len(matches[0]) > 10:
                raise forms.ValidationError("줄마다 만원 단위 가격 하나와 매물 구분을 200자 이내로 입력하세요.")
            amount = int(matches[0].replace(",", "")) * 10000
            if amount < 1:
                raise forms.ValidationError("0원은 입력할 수 없습니다.")
            rows.append((line.strip(), amount))
        return rows


class LienForm(forms.ModelForm):
    class Meta:
        model = VehicleLien
        fields = ("lender", "amount", "as_of", "source")
        widgets = {"as_of": forms.DateInput(attrs={"type": "date"})}

    def clean_as_of(self):
        day = self.cleaned_data["as_of"]
        if day > timezone.localdate():
            raise forms.ValidationError("확인일을 다시 확인하세요.")
        return day

    def clean_amount(self):
        amount = self.cleaned_data["amount"]
        if not amount:
            raise forms.ValidationError("1원 이상을 입력하세요.")
        return amount


def comparison(asset, today):
    prices = list(asset.prices.all())
    if asset.kind == "vehicle":
        quotes = [p for p in prices if p.day == today]
        amounts = [p.amount for p in quotes]
        if not amounts:
            return {}
        return {"low": min(amounts), "high": max(amounts), "middle": median(amounts),
                "sources": len({p.source for p in quotes}), "samples": len(amounts),
                "by_source": [(s, median(p.amount for p in quotes if p.source == s))
                              for s in sorted({p.source for p in quotes})]}
    kb = next((p for p in prices if p.source == "KB시세"), None)
    trades = [p.amount for p in prices if p.source == "실거래가" and today - timedelta(days=89) <= p.day <= today]
    result = {"kb": kb, "samples": len(trades)}
    if trades:
        result["middle"] = median(trades)
        if kb:
            result["gap"] = result["middle"] - kb.amount
            result["percent"] = result["gap"] * 100 / kb.amount
    return result


def secured_loan(user, pk):
    loan = get_object_or_404(assigned_loans(user), pk=pk)
    if not asset_type(loan):
        raise Http404
    return loan


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def collateral(request, pk):
    loan = secured_loan(request.user, pk)
    kind = asset_type(loan)
    vehicle = kind == "vehicle"
    assets = loan.assets.filter(kind=kind).defer("registration").order_by("pk")
    selected = request.GET.get("asset")
    asset = get_object_or_404(assets, pk=selected) if selected and selected.isdecimal() and len(selected) < 19 else assets.first()
    action = request.POST.get("action")
    if request.method == "POST" and action != "add":
        if not asset or request.POST.get("asset") != str(asset.pk):
            raise Http404
    forms_by_action = {
        "add": AssetForm(vehicle, request.POST if action == "add" else None),
        "price": PriceForm(vehicle, request.POST if action == "price" else None),
    }
    if vehicle:
        forms_by_action["listings"] = ListingForm(request.POST if action == "listings" else None)
        forms_by_action["scan"] = ScanForm(request.POST, request.FILES) if action == "scan" else ScanForm()
        forms_by_action["lien"] = LienForm(request.POST if action == "lien" else None)
    else:
        forms_by_action["lookup"] = ApartmentQuery(request.POST if action == "lookup" else None)
    market = None
    if request.method == "POST":
        if action not in forms_by_action:
            raise Http404
        form = forms_by_action[action]
        if form.is_valid():
            data = form.cleaned_data
            if action == "add":
                asset, created = assets.get_or_create(
                    loan=loan, kind=kind, identifier=data["identifier"], defaults={"description": data["description"]},
                )
                if not created:
                    form.add_error("identifier", "이미 등록된 담보입니다.")
            elif action == "lookup":
                try:
                    market = lookup(data, asset.prices.filter(source="KB시세").first())
                except forms.ValidationError as error:
                    form.add_error(None, error)
            elif action == "listings":
                today = timezone.localdate()
                for label, amount in data["listings"]:
                    asset.prices.get_or_create(source=data["source"], day=today, reference=label, amount=amount)
            elif action == "price":
                if asset.prices.filter(**data).exists():
                    form.add_error("reference", "같은 자료가 있습니다. 다른 매물이면 구분 정보를 입력하세요.")
                else:
                    asset.prices.create(**data)
            elif action == "lien":
                asset.liens.create(**data)
            elif action == "scan":
                raw = data["scan"].read()
                asset.registration = raw
                asset.extension = "pdf" if raw.startswith(b"%PDF") else "png" if raw.startswith(b"\x89PNG") else "jpg"
                asset.save(update_fields=["registration", "extension"])
            if action != "lookup" and not form.errors:
                messages.success(request, "저장했습니다.")
                return redirect(f"{request.path}?asset={asset.pk}")
    today = timezone.localdate()
    return render(request, "customers/collateral.html", {
        "loan": loan, "vehicle": vehicle, "assets": assets, "asset": asset, "forms": forms_by_action,
        "market": market, "stats": comparison(asset, today) if asset else {}, "today": today,
    })


@login_required
@never_cache
@require_GET
def registration(request, pk, asset_id):
    loan = secured_loan(request.user, pk)
    if asset_type(loan) != "vehicle":
        raise Http404
    asset = get_object_or_404(loan.assets, pk=asset_id, kind="vehicle")
    if not asset.registration:
        raise Http404
    response = HttpResponse(bytes(asset.registration), content_type="application/octet-stream")
    response["Content-Disposition"] = f'attachment; filename="registration.{asset.extension}"'
    return response
