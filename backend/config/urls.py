from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import path
from .metrics import metrics

from customers import adjustments, portfolio, views
from customers import desk_tools
from customers.ai_client import analyze_scan
from customers import reports
from customers.bank_import import bank_import, demo_file
from customers.plan_review import review_plan, review_queue
from customers.statistics import recovery_stats
from customers.legal import legal_cases
from customers.record_actions import record_action
from customers.collection_log import collection_log
from customers.promise_board import promise_board
from customers.manual import manual
from customers.background import background_scan
from customers.pipeline_metrics import pipeline_metrics

urlpatterns = [
    path("metrics", metrics, name="metrics"),
    path("pipeline-metrics", pipeline_metrics, name="pipeline_metrics"),
    path("api/loans/<int:pk>/scans/<int:doc>/background/", background_scan, name="background_scan"),
    path("work/manual/", manual, name="manual"),
    path("work/promises/", promise_board, name="promise_board"),
    path("api/loans/<int:pk>/scans/<int:doc>/analyze/", analyze_scan, name="analyze_scan"),
    path("work/loans/<int:pk>/bank/", bank_import, name="bank_import"),
    path("work/loans/<int:pk>/bank/demo/", demo_file, name="demo_file"),
    path("work/plan-reviews/", review_queue, name="review_queue"),
    path("work/loans/<int:pk>/plans/<int:doc>/", review_plan, name="plan_review"),
    path("work/statistics/", recovery_stats, name="recovery_stats"),
    path("work/loans/<int:pk>/legal/<slug:kind>/", legal_cases, name="legal_cases"),
    path("work/loans/<int:pk>/legal/<slug:kind>/<int:case_id>/", legal_cases, name="legal_detail"),
    path("work/loans/<int:pk>/legal/<slug:kind>/<int:case_id>/delete/", legal_cases, {"deleting": True}, name="legal_delete"),
    path("work/loans/<int:pk>/records/<slug:kind>/<int:record_id>/<slug:action>/", record_action, name="record_action"),
    path("work/loans/<int:pk>/calls/", desk_tools.add_call, name="add_call"),
    path("work/loans/<int:pk>/receipts/", desk_tools.receipts, name="receipts"),
    path("work/loans/<int:pk>/assets/", desk_tools.collateral, name="collateral"),
    path("work/loans/<int:pk>/assets/<int:asset_id>/registration/", desk_tools.registration, name="registration"),
    path("work/loans/<int:pk>/collections/", collection_log, name="collection_log"),
    path("", auth_views.LoginView.as_view(), name="login"),
    path("work/", views.workspace, name="workspace"),
    path("work/loans/<int:pk>/", views.loan_detail, name="loan_detail"),
    path("work/loans/<int:pk>/contract/", reports.contract_detail, name="contract_detail"),
    path("work/loans/<int:pk>/credit-report/", reports.credit_report, name="credit_report"),
    path("work/loans/<int:pk>/notice/", views.notice_preview, name="notice_preview"),
    path("work/loans/<int:pk>/adjust/<slug:kind>/", adjustments.case_page, name="adjustment"),
    path("work/loans/<int:pk>/scan/<int:doc>/", adjustments.download, name="case_scan"),
    path("api/loans/search/", portfolio.search_portfolio, name="portfolio_search"),
    path("api/loans/open/", portfolio.open_loans, name="loans_open"),
    path("api/loans/assign/", portfolio.assign_loans, name="loans_assign"),
    path("api/loans/<int:pk>/customer/value/", views.customer_value, name="customer_value"),
    path("api/loans/<int:pk>/customer/form/", views.customer_form, name="customer_form"),
    path("api/loans/<int:pk>/customer/dial/", views.customer_dial, name="customer_dial"),
    path("api/loans/<int:pk>/customer/", views.edit_customer, name="customer_edit"),
    path("api/loans/<int:pk>/search/", views.search_loan_detail, name="loan_search"),
    path("api/loans/<int:pk>/adjust/<slug:kind>/reference/", adjustments.save_reference, name="case_reference"),
    path("api/loans/<int:pk>/adjust/<slug:kind>/capture/", adjustments.save_capture, name="case_capture"),
    path("api/loans/<int:pk>/adjust/<slug:kind>/scan/", adjustments.save_scan, name="case_upload"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("admin/", admin.site.urls),
]
