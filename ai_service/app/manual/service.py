"""가상 교육자료의 키워드 검색. 답변은 등록된 본문만 반환한다."""
ARTICLES = [
    ("입금 확인", ("입금", "납입"), ("약속", "연체"),
     "납입 약속만으로는 연체가 해소되지 않습니다. 채권 상세에서 입금 확인 시각과 미납 내역을 확인하세요."),
    ("변제계획서 검토", ("변제계획", "변제금"), ("검토", "확인", "승인"),
     "원본과 월 변제금, 횟수, 총액을 대조하세요. 당사 배정액은 별도 근거를 확인한 뒤 관리자에게 검토를 요청하세요."),
    ("담당자 변경", ("담당", "배정"), ("변경", "해제", "조회"),
     "전체 채권 조회에서 관리자가 정·부담당자를 확인합니다. 배정이 해제된 근무자는 해당 채권을 다시 열 수 없습니다."),
]


def search_manual(question):
    matches = []
    for title, topics, details, body in ARTICLES:
        if any(t in question for t in topics) and any(d in question for d in details):
            matches.append({"source": f"실습 매뉴얼 · {title}", "text": body})
    return {"status": "FOUND" if matches else "NOT_FOUND", "results": matches}
