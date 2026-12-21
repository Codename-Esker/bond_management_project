from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import models, transaction
from django.core.validators import MinValueValidator, MaxValueValidator
from django.utils import timezone


class MemberSequence(models.Model):
    year = models.PositiveIntegerField(primary_key=True)
    last_number = models.PositiveIntegerField(default=0)


def issue_member_number():
    year = timezone.localdate(timezone=ZoneInfo("Asia/Seoul")).year
    with transaction.atomic():
        sequence, _ = MemberSequence.objects.get_or_create(year=year)
        while True:
            MemberSequence.objects.filter(pk=year).update(last_number=models.F("last_number") + 1)
            sequence.refresh_from_db()
            if sequence.last_number > 99999999:
                raise ValueError("올해 발급 가능한 회원번호를 모두 사용했습니다.")
            number = f"{year % 100:02d}-{sequence.last_number:08d}"
            if not Customer.objects.filter(member_number=number).exists():
                return number


class Customer(models.Model):
    member_number = models.CharField("회원번호", max_length=30, unique=True)
    name = models.CharField("이름", max_length=60)
    birth_prefix = models.CharField("주민등록번호 앞 6자리", max_length=6)
    phone = models.CharField("휴대폰 번호", max_length=13)
    address = models.CharField("집주소", max_length=200, blank=True)
    company = models.CharField("직장명", max_length=100, blank=True)
    work_address = models.CharField("직장주소", max_length=200, blank=True)
    bank_name = models.CharField("주거래은행", max_length=60, blank=True)
    account_number = models.CharField("계좌번호", max_length=40, blank=True)
    work_phone = models.CharField("직장 유선번호", max_length=30, blank=True)

    def save(self, *args, **kwargs):
        if self._state.adding and not self.member_number:
            with transaction.atomic():
                self.member_number = issue_member_number()
                return super().save(*args, **kwargs)
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.member_number} · {self.name}"


class Loan(models.Model):
    contract_number = models.CharField("대출계약번호", max_length=64, null=True, blank=True, unique=True)
    interest_rate = models.DecimalField("약정금리(%)", max_digits=5, decimal_places=2, null=True, blank=True,
                                        validators=[MinValueValidator(0)])
    penalty_rate = models.DecimalField("연체금리(%)", max_digits=5, decimal_places=2, null=True, blank=True,
                                       validators=[MinValueValidator(0)])
    installment_count = models.PositiveSmallIntegerField("총 회차", null=True, blank=True,
                                                          validators=[MinValueValidator(1)])
    primary_owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="정담당자", related_name="primary_loans",
        on_delete=models.SET_NULL, null=True, blank=True,
    )
    secondary_owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="부담당자", related_name="secondary_loans",
        on_delete=models.SET_NULL, null=True, blank=True,
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(primary_owner=models.F("secondary_owner")),
                name="different_loan_owners",
            )
        ]

    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="loans")
    name = models.CharField("대출명", max_length=80)
    principal = models.PositiveBigIntegerField("대출금액")
    balance = models.PositiveBigIntegerField("대출잔액")
    start_date = models.DateField("대출일자")
    due_date = models.DateField("만기일자")
    payment_day = models.PositiveSmallIntegerField("약정일")
    overdue_days = models.PositiveSmallIntegerField("연체일수 예시", default=0)
    repayment = models.CharField("상환방식", max_length=50)
    installment = models.PositiveBigIntegerField("납입금액")
    unpaid_due = models.DateField("최초 미납 약정일", null=True, blank=True)


class AccountStatement(models.Model):
    loan = models.OneToOneField(Loan, on_delete=models.CASCADE, related_name="statement")
    account = models.CharField("가상계좌 식별자", max_length=80, unique=True)
    checked_at = models.DateTimeField("입금 확인 시각")
    charges = models.JSONField("전체 약정 회차")
    deposits = models.JSONField("확정 입금내역")


class DemoCreditReport(models.Model):
    guarantee = models.CharField("보증 채무", max_length=100, blank=True)
    public_info = models.CharField("공공정보", max_length=100, blank=True)
    adjustment_info = models.CharField("채무조정 정보", max_length=100, blank=True)
    customer = models.OneToOneField(Customer, on_delete=models.CASCADE)
    as_of = models.DateField("모의 보고서 기준일")


class DemoExternalDebt(models.Model):
    overdue_since = models.DateField("연체 발생일", null=True, blank=True)
    report = models.ForeignKey(DemoCreditReport, related_name="debts", on_delete=models.CASCADE)
    lender = models.CharField("가상 금융기관", max_length=60)
    product = models.CharField("대출 구분", max_length=50)
    balance = models.PositiveBigIntegerField("잔액")
    overdue = models.PositiveBigIntegerField("연체금액", default=0)


class Adjustment(models.Model):
    approved_review = models.ForeignKey("PlanReview", null=True, blank=True,
                                        on_delete=models.SET_NULL, related_name="+")
    TYPES = (("rehab", "개인회생"), ("bankruptcy", "파산"), ("recovery", "신용회복"))
    loan = models.ForeignKey(Loan, on_delete=models.CASCADE, related_name="adjustments")
    kind = models.CharField(max_length=16, choices=TYPES)
    reference = models.CharField("사건번호 / 접수번호", max_length=100, blank=True)
    note = models.TextField("구두 상담 내용", blank=True)

    class Meta:
        unique_together = ("loan", "kind")


class CaseProgress(models.Model):
    case = models.ForeignKey(Adjustment, on_delete=models.CASCADE, related_name="events")
    event_date = models.DateField("진행일")
    detail = models.TextField("기관에서 확인한 진행 내용")
    recorded_at = models.DateTimeField(auto_now_add=True)


class CaseScan(models.Model):

    case = models.ForeignKey(Adjustment, on_delete=models.CASCADE, related_name="scans")
    filename = models.CharField(max_length=255)
    original = models.BinaryField()
    uploaded = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=150)
    plan = models.JSONField(default=dict)
    is_capture = models.BooleanField(default=False)
    case_reference = models.CharField(max_length=100, blank=True)
    receipt_date = models.DateField(null=True, blank=True)


class CollectionEntry(models.Model):
    CHANNELS = [(v, v) for v in ("전화", "방문", "문자", "우편", "메신저", "기타 추심")]
    RESULTS = [(v, v) for v in ("상담 완료", "부재", "발송 기록", "납입 약속", "재연락 요청", "기타")]

    loan = models.ForeignKey(Loan, on_delete=models.CASCADE, related_name="collection_entries")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    channel = models.CharField("활동 유형", max_length=12, choices=CHANNELS)
    result = models.CharField("처리 결과", max_length=12, choices=RESULTS)
    note = models.TextField("활동 내용", max_length=1500)
    promise_date = models.DateField("납입 약속일", null=True, blank=True)
    promise_amount = models.PositiveBigIntegerField("약속 금액(원)", null=True, blank=True)
    follow_up = models.DateField("다음 연락일", null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-pk"]


class CallNote(models.Model):
    loan = models.ForeignKey(Loan, on_delete=models.CASCADE, related_name="calls")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    agent = models.CharField(max_length=320)
    created_at = models.DateTimeField(auto_now_add=True)
    caller = models.CharField(max_length=32, blank=True)
    receiver = models.CharField(max_length=32)
    body = models.TextField(max_length=2000)

    class Meta:
        ordering = ["-created_at", "-pk"]


class Asset(models.Model):
    loan = models.ForeignKey(Loan, on_delete=models.CASCADE, related_name="assets")
    kind = models.CharField(max_length=12)
    identifier = models.CharField(max_length=200)
    description = models.CharField(max_length=160)
    registration = models.BinaryField(blank=True)
    extension = models.CharField(max_length=4, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["loan", "kind", "identifier"], name="unique_loan_asset")
        ]


class MarketPrice(models.Model):
    asset = models.ForeignKey(Asset, on_delete=models.CASCADE, related_name="prices")
    source = models.CharField(max_length=30)
    day = models.DateField()
    amount = models.PositiveBigIntegerField()
    reference = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-day", "-pk"]


class VehicleLien(models.Model):
    asset = models.ForeignKey(Asset, on_delete=models.CASCADE, related_name="liens")
    lender = models.CharField("채권자", max_length=80)
    amount = models.PositiveBigIntegerField("채권최고액(원)")
    as_of = models.DateField("확인일")
    source = models.CharField("확인 자료", max_length=100)


class LegalCase(models.Model):
    TYPES = [
        ("order", "지급명령"), ("suit", "소장"), ("execution", "강제집행"),
        ("attachment", "가압류"), ("injunction", "가처분"),
    ]
    loan = models.ForeignKey(Loan, on_delete=models.CASCADE, related_name="legal_cases")
    kind = models.CharField(max_length=16, choices=TYPES)
    court = models.CharField("관할 법원", max_length=100, blank=True)
    number = models.CharField("사건번호", max_length=80, blank=True)
    filed_on = models.DateField("접수일", null=True, blank=True)
    amount = models.PositiveBigIntegerField("청구금액(원)", null=True, blank=True)
    status = models.CharField("진행 상태", max_length=12, choices=[
        (v, v) for v in ("검토", "준비", "접수", "진행 중", "보류", "종결")
    ], default="검토")
    next_date = models.DateField("다음 확인일", null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at", "-pk"]
        constraints = [
            models.UniqueConstraint(fields=["loan", "kind", "court", "number"],
                                    condition=~models.Q(number=""), name="unique_numbered_case")
        ]


class LegalEvent(models.Model):
    case = models.ForeignKey(LegalCase, on_delete=models.CASCADE, related_name="events")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=12)
    note = models.TextField(max_length=2000)
    changes = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at", "-pk"]


class PlanReview(models.Model):
    STATES = [("pending", "승인 대기"), ("approved", "승인"), ("returned", "반려"), ("withdrawn", "승인 취소")]
    scan = models.ForeignKey(CaseScan, on_delete=models.CASCADE, related_name="reviews")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created = models.DateTimeField(auto_now_add=True)
    reference = models.CharField(max_length=100, blank=True)
    state = models.CharField(max_length=12, choices=STATES)
    plan = models.JSONField(default=dict)
    comment = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ["-pk"]


class CreditScore(models.Model):
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="scores")
    as_of = models.DateField("점수 기준일")
    nice = models.PositiveSmallIntegerField(null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(1000)])
    kcb = models.PositiveSmallIntegerField(null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(1000)])

    class Meta:
        ordering = ["-as_of", "-pk"]
        constraints = [models.UniqueConstraint(fields=["customer", "as_of"], name="unique_customer_score_day")]


class CreditAccess(models.Model):
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="credit_accesses")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    viewed_at = models.DateTimeField(auto_now_add=True)
    report_date = models.DateField(null=True)
    contracts = models.PositiveIntegerField(null=True)
    balance = models.PositiveBigIntegerField(null=True)
    score = models.ForeignKey(CreditScore, on_delete=models.SET_NULL, null=True)

    class Meta:
        ordering = ["-pk"]


class ScanJob(models.Model):
    """원본 재분석 이력. 삭제된 문서도 추적할 수 있게 내부 번호만 남긴다."""
    job_id = models.CharField(max_length=32, primary_key=True)
    user_id = models.PositiveBigIntegerField()
    loan_id = models.PositiveBigIntegerField()
    scan_id = models.PositiveBigIntegerField()
    status = models.CharField(max_length=10, default="QUEUED")
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    started_at = models.DateTimeField(null=True)
    finished_at = models.DateTimeField(null=True)
    result_code = models.CharField(max_length=64, blank=True)
