import re


from django import forms

from .models import Customer


class CustomerForm(forms.ModelForm):
    class Meta:
        model = Customer
        fields = ["phone", "address", "company", "work_address", "work_phone", "bank_name", "account_number"]
        widgets = {
            "phone": forms.TextInput(attrs={"type": "tel", "aria-label": "휴대폰 번호"}),
        }

    def clean_phone(self):
        value = self.cleaned_data["phone"]
        match = re.fullmatch(r"(010)-?([0-9]{4})-?([0-9]{4})", value)
        if not match:
            raise forms.ValidationError("휴대폰 번호를 010-0000-0000 형식으로 입력하세요.")
        return "-".join(match.groups())

    def clean_account_number(self):
        value = self.cleaned_data["account_number"]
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
