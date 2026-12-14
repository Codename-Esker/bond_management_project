from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import path

from customers import adjustments, portfolio, views
from customers.collection_log import collection_log

urlpatterns = [
    path("work/loans/<int:pk>/collections/", collection_log, name="collection_log"),
    path("", auth_views.LoginView.as_view(), name="login"),
    path("work/", views.workspace, name="workspace"),
    path("work/loans/<int:pk>/", views.loan_detail, name="loan_detail"),
    path("work/loans/<int:pk>/credit-report/", views.credit_report, name="credit_report"),
    path("work/loans/<int:pk>/notice/", views.notice_preview, name="notice_preview"),
    path("work/loans/<int:pk>/adjust/<slug:kind>/", adjustments.case_page, name="adjustment"),
    path("work/loans/<int:pk>/scan/<int:doc>/", adjustments.download, name="case_scan"),
    path("api/loans/search/", portfolio.search_portfolio, name="portfolio_search"),
    path("api/loans/open/", portfolio.open_loans, name="loans_open"),
    path("api/loans/assign/", portfolio.assign_loans, name="loans_assign"),
    path("api/loans/<int:pk>/customer/", views.edit_customer, name="customer_edit"),
    path("api/loans/<int:pk>/search/", views.search_loan_detail, name="loan_search"),
    path("api/loans/<int:pk>/adjust/<slug:kind>/reference/", adjustments.save_reference, name="case_reference"),
    path("api/loans/<int:pk>/adjust/<slug:kind>/capture/", adjustments.save_capture, name="case_capture"),
    path("api/loans/<int:pk>/adjust/<slug:kind>/scan/", adjustments.save_scan, name="case_upload"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("admin/", admin.site.urls),
]
