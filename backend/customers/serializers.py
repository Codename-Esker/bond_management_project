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


class OpenLoansSerializer(PortfolioSearchSerializer):
    loans = serializers.ListField(child=serializers.CharField(trim_whitespace=False), default=list)


class AssignLoansSerializer(OpenLoansSerializer):
    new_primary = serializers.CharField(default="", allow_blank=True, trim_whitespace=False)
    new_secondary = serializers.CharField(default="", allow_blank=True, trim_whitespace=False)
