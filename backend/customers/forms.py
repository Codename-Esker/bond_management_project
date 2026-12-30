import re


from django import forms

from .models import Adjustment, Customer
from .privacy import mask_account, mask_address, mask_phone


PRIVATE_FIELDS = {
    "phone": ("휴대폰번호", mask_phone),
    "address": ("집주소", mask_address),
    "work_address": ("직장주소", mask_address),
    "account_number": ("계좌번호", mask_account),
    "work_phone": ("직장 유선번호", mask_phone),
}


class CustomerForm(forms.ModelForm):
    class Meta:
        model = Customer
        fields = ["phone", "address", "company", "work_address", "work_phone", "bank_name", "account_number"]
        widgets = {
            "phone": forms.TextInput(attrs={"type": "tel", "aria-label": "휴대폰 번호"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # 번호가 없는 기존 고객도 다른 항목을 수정할 수 있습니다.
        if self.instance.pk and not self.instance.phone:
            self.fields["phone"].required = False

    def clean(self):
        data = super().clean()
        for field in PRIVATE_FIELDS:
            if field in self.changed_data and "*" in data.get(field, ""):
                self.add_error(field, "마스킹된 값은 저장할 수 없습니다.")
        return data

    def clean_phone(self):
        value = self.cleaned_data["phone"]
        if self.instance.pk and "phone" not in self.changed_data:
            return value
        match = re.fullmatch(r"(010)-?([0-9]{4})-?([0-9]{4})", value)
        if not match:
            raise forms.ValidationError("휴대폰 번호를 010-0000-0000 형식으로 입력하세요.")
        return "-".join(match.groups())

    def clean_account_number(self):
        value = self.cleaned_data["account_number"]
        if self.instance.pk and "account_number" not in self.changed_data:
            return value
        if value and not re.fullmatch(r"[0-9]+(?:-[0-9]+)*", value):
            raise forms.ValidationError("계좌번호에는 숫자와 하이픈을 입력하세요.")
        return value


SEARCH_FIELDS = {
    "member": ("회원번호", "customer__member_number__icontains"),
    "name": ("이름", "customer__name__icontains"),
    "birth": ("주민번호 앞 6자리", "customer__birth_prefix"),
    "phone": ("휴대폰번호", "digits__contains"),
    "loan": ("대출명", "name__icontains"),
    "principal": ("대출금액", "principal"),
    "balance": ("대출잔액", "balance"),
}


class SearchForm(forms.Form):
    field = forms.ChoiceField(label="검색 항목", choices=[(k, v[0]) for k, v in SEARCH_FIELDS.items()])
    query = forms.CharField(label="검색어", max_length=80)

    def clean_query(self):
        value = self.cleaned_data["query"]
        field = self.cleaned_data.get("field")
        if field in ("principal", "balance"):
            value = value.removesuffix("원").strip().replace(",", "")
            if not re.fullmatch(r"[0-9]{1,19}", value):
                raise forms.ValidationError("금액을 원 단위 숫자로 입력하세요.")
        elif field == "phone":
            value = value.replace("-", "").replace(" ", "")
            if not re.fullmatch(r"[0-9]+", value):
                raise forms.ValidationError("휴대폰 번호의 숫자를 입력하세요.")
        elif field == "birth" and not re.fullmatch(r"[0-9]{6}", value):
            raise forms.ValidationError("앞 6자리를 입력하세요.")
        return value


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
    scan = forms.FileField(label="PDF 또는 이미지", widget=forms.ClearableFileInput(attrs={"accept": ".pdf,.png,.jpg,.jpeg,.webp"}))

    def clean_scan(self):
        file = self.cleaned_data["scan"]
        if file.size > 10 * 1024 * 1024:
            raise forms.ValidationError("10MB 이하 파일을 선택하세요.")
        head = file.read(12)
        file.seek(0)
        if not (head.startswith(b"RIFF") and head[8:] == b"WEBP") and not head.startswith((b"%PDF-", b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")):
            raise forms.ValidationError("PDF, JPG, PNG 또는 WEBP 파일을 선택하세요.")
        return file
