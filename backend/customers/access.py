from django.contrib.auth import get_user_model
from django.db.models import Q

from .models import Loan


def assigned_loans(user):
    loans = Loan.objects.select_related("customer").order_by("customer__member_number", "pk")
    if user.is_superuser:
        return loans
    return loans.filter(Q(primary_owner=user) | Q(secondary_owner=user))


def employees():
    return get_user_model().objects.filter(is_active=True, is_superuser=False).only(
        "username", "first_name", "last_name"
    ).order_by("username")
