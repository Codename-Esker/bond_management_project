import re

from rest_framework import serializers

from .forms import CaptureForm, Consultation, CustomerForm, ScanForm, SearchForm


class FormSerializer(serializers.BaseSerializer):
    def to_internal_value(self, data):
        self.form = self.form_class(
            data=data, files=self.context.get("files"), **self.context.get("form_options", {}),
        )
        if not self.form.is_valid():
            raise serializers.ValidationError(self.form.errors)
        return self.form.cleaned_data


class CustomerSerializer(FormSerializer):
    form_class = CustomerForm


class LoanSearchSerializer(FormSerializer):
    form_class = SearchForm


class ConsultationSerializer(FormSerializer):
    form_class = Consultation


class CaptureSerializer(FormSerializer):
    form_class = CaptureForm


class ScanSerializer(FormSerializer):
    form_class = ScanForm


class PortfolioSearchSerializer(serializers.Serializer):
    member = serializers.CharField(default="", allow_blank=True)
    customer = serializers.CharField(default="", allow_blank=True)
    product = serializers.CharField(default="", allow_blank=True)
    birth = serializers.CharField(default="", allow_blank=True)
    primary_owner = serializers.RegexField(r"\A(?:none|[0-9]{1,18})\Z", default="", allow_blank=True)
    secondary_owner = serializers.RegexField(r"\A(?:none|[0-9]{1,18})\Z", default="", allow_blank=True)


def valid_id(value):
    """DB 정수 범위 안의 양수만 허용하고 공백과 앞자리 0은 거절합니다."""
    return bool(re.fullmatch(r"[1-9][0-9]{0,18}", value)) and int(value) < 2**63


class OpenLoansSerializer(PortfolioSearchSerializer):
    loans = serializers.ListField(child=serializers.CharField(trim_whitespace=False), default=list)

    def validate_loans(self, values):
        # 하나라도 잘못된 번호가 섞이면 부분 처리하지 않습니다.
        return {int(value) for value in values} if all(map(valid_id, values)) else set()


class AssignLoansSerializer(OpenLoansSerializer):
    new_primary = serializers.CharField(default="", allow_blank=True, trim_whitespace=False)
    new_secondary = serializers.CharField(default="", allow_blank=True, trim_whitespace=False)

    def validate(self, data):
        changes = {}
        for role in ("primary", "secondary"):
            value = data[f"new_{role}"]
            if not value:
                continue
            if value != "none" and not valid_id(value):
                changes.clear()
                break
            changes[f"{role}_owner_id"] = None if value == "none" else int(value)
        data["changes"] = changes
        return data


class ManualSearchSerializer(serializers.Serializer):
    question = serializers.CharField(max_length=300)
    mode = serializers.ChoiceField(choices=["keyword", "ai"], default="keyword")

    def validate_question(self, value):
        if re.search(r"(?:[0-9][\s.()-]*){6,}|@|\d{4}\s*개회", value):
            raise serializers.ValidationError("개인정보나 식별번호를 빼고 업무 절차만 질문하세요.")
        return value


class ScanAnalysisSerializer(serializers.Serializer):
    mode = serializers.ChoiceField(choices=["extract", "rules", "ai"])
    force = serializers.BooleanField(default=False)
    text = serializers.CharField(default="", allow_blank=True, max_length=30000)
    company = serializers.CharField(default="", allow_blank=True, max_length=120)
    number = serializers.CharField(default="", allow_blank=True, max_length=40)

    def validate(self, data):
        if data["mode"] == "extract":
            return data
        if not data["text"]:
            raise serializers.ValidationError("원문을 입력하세요.")
        if not data["company"]:
            if data["number"]:
                raise serializers.ValidationError("채권번호와 함께 당사명을 입력하세요.")
            if data["mode"] == "ai" and len(data["text"]) > 4000:
                raise serializers.ValidationError("AI 비교는 4,000자 이내입니다.")
        return data


class BackgroundScanSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=["compare_original"])
