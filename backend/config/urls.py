from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import path

from customers import views
from customers import adjustments

urlpatterns = [
    path("", auth_views.LoginView.as_view(), name="login"),
    path("work/", views.workspace, name="workspace"),
    path("work/loans/<int:pk>/", views.loan_detail, name="loan_detail"),
    path("work/loans/<int:pk>/credit-report/", views.credit_report, name="credit_report"),
    path("work/loans/<int:pk>/notice/", views.notice_preview, name="notice_preview"),
    path("work/loans/<int:pk>/adjust/<slug:kind>/", adjustments.case_page, name="adjustment"),
    path("work/loans/<int:pk>/scan/<int:doc>/", adjustments.download, name="case_scan"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("admin/", admin.site.urls),
]
