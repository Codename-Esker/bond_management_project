from django.db.models import Q

from .models import Loan


def assigned_loans(user):
    loans = Loan.objects.select_related("customer").order_by("customer__member_number", "pk")
    if user.is_superuser:
        return loans
    return loans.filter(Q(primary_owner=user) | Q(secondary_owner=user))
