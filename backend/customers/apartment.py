"""공공데이터포털 아파트 매매 조회. 지역과 계약월만 외부로 전송한다."""
import os
from datetime import date
from decimal import Decimal, InvalidOperation
from statistics import median
from urllib.parse import urlencode
from urllib.request import urlopen
from xml.etree import ElementTree

from django import forms
from django.utils import timezone


class ApartmentQuery(forms.Form):
    district = forms.RegexField(r"^[0-9]{5}$", label="법정동코드 앞 5자리")
    month = forms.DateField(label="계약월", input_formats=["%Y-%m"], widget=forms.DateInput(attrs={"type": "month"}))
    dong = forms.CharField(label="법정동", max_length=50)
    apartment = forms.CharField(label="단지명", max_length=100)
    area = forms.DecimalField(label="전용면적(㎡, ±0.5㎡)", max_digits=10, decimal_places=4, min_value=Decimal("1"))

    def clean_month(self):
        month = self.cleaned_data["month"]
        if month > timezone.localdate():
            raise forms.ValidationError("계약월을 확인하세요.")
        return month


def lookup(query, kb):
    key = os.getenv("MOLIT_API_KEY")
    if not key:
        raise forms.ValidationError("국토교통부 인증키가 설정되지 않았습니다. 직접 비교 자료를 등록할 수 있습니다.")
    url = "https://apis.data.go.kr/1613000/RTMSDataSvcAptTrade/getRTMSDataSvcAptTrade"
    params = {"serviceKey": key, "LAWD_CD": query["district"],
              "DEAL_YMD": query["month"].strftime("%Y%m"), "numOfRows": 1000}
    trades = []
    try:
        for page in range(1, 6):
            params["pageNo"] = page
            with urlopen(url + "?" + urlencode(params), timeout=5) as response:
                root = ElementTree.fromstring(response.read(6_000_000))
            if root.findtext(".//resultCode", "").strip() not in ("00", "000"):
                raise ValueError
            for item in root.findall(".//item"):
                row = {field.tag: (field.text or "").strip() for field in item}
                if row.get("cdealDay") or row.get("cdealType") in ("O", "Y", "해제"):
                    continue
                if row["umdNm"] != query["dong"] or row["aptNm"] != query["apartment"]:
                    continue
                if abs(Decimal(row["excluUseAr"]) - query["area"]) > Decimal("0.5"):
                    continue
                day = date(int(row["dealYear"]), int(row["dealMonth"]), int(row["dealDay"]))
                amount = int(row["dealAmount"].replace(",", "")) * 10000
                trades.append((day, row["excluUseAr"], row.get("floor", "-"), amount))
            if page * 1000 >= int(root.findtext(".//totalCount", "")):
                break
        else:
            raise ValueError
    except (OSError, ValueError, InvalidOperation, KeyError, ElementTree.ParseError):
        raise forms.ValidationError("전체 거래를 확인하지 못했습니다. 인증키, 지역코드와 서비스 상태를 확인하세요.") from None
    middle = median(t[3] for t in trades) if trades else None
    return {"trades": sorted(trades, reverse=True), "middle": middle,
            "gap": middle - kb.amount if kb and middle else None}
