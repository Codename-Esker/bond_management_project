# STEP 35-1 · Discord 장애 알림

기존 Grafana와 Prometheus를 사용합니다. 서버 관리 권한이 있는 비공개 Discord 채널을 이용하세요. 이 단계는 새 컨테이너를 만들지 않습니다.

## 연락처 만들기

1. Discord 서버 설정에서 연동 또는 Integrations → Webhooks → 새 웹후크를 선택합니다. 채널을 확인하고 저장한 뒤 URL을 복사합니다.
2. http://127.0.0.1:3000/alerting/notifications 에서 Grafana Alertmanager를 선택하고 Contact points → Add contact point 로 이동합니다.
3. 이름을 Bond-Discord 로 지정하고 Discord 연동 한 개만 추가합니다. Webhook URL에 붙여 넣고 복구 알림 비활성화 옵션은 끈 상태로 둡니다.
4. 선택 사항인 Message에는 아래 템플릿을 사용합니다. 등록 규칙에는 업무 문서 원문과 고객별 식별자를 넣지 않습니다.

       {{ if eq .Status "firing" }}[점검 필요]{{ else }}[복구]{{ end }} 채권관리
       {{ range .Alerts }}{{ .Labels.alertname }} · {{ .Annotations.summary }}
       {{ end }}

5. Test → Send test notification 을 눌러 대상 채널에서 확인한 뒤 Save contact point 를 누르세요. 주소와 비밀번호를 소스, 채팅, 스크린샷에 넣지 마세요. 노출 시 웹훅을 교체하세요.

## 등록과 검사

    bash bond-docker.sh grafana-check
    bash bond-docker.sh alerts-init
    sleep 90
    bash bond-docker.sh alerts-check

alerts-init 은 관리자 인증으로 로컬 Grafana API에 전용 폴더와 누락된 규칙을 추가합니다. 기존 정책은 변경하지 않습니다. 등록 직후부터 조건에 따라 외부 채널에 알림이 전달될 수 있습니다. 웹훅은 Grafana가 데이터 볼륨에 관리합니다. 일반 stop과 start 후에도 유지됩니다. alerts-check 는 읽기 전용입니다.

## 기준

- 수집 대상 이상 — 네 대상 중 하나 이상이 2분간 UP이 아닌 경우
- Redis 조회 실패 — 조회 실패가 1분간 유지
- 워커 응답 지연 — 최근 75초 응답 표시가 사라진 상태가 1분간 유지
- 문서 처리 지연 — 장시간 대기 또는 만료 의심이 1분간 유지
- 문서 분석 반복 실패 — 최근 5분간 FAILED 2건 이상. REVIEW 제외

평가 주기와 알림 묶음 대기시간만큼 실제 도착이 늦을 수 있습니다. 대상 수집 자체가 중단되면 하위 지표의 데이터 없음은 정상으로 처리해 중복을 줄입니다. 쿼리 오류는 Grafana의 별도 오류 상태가 됩니다. 지표 하나만 사라지는 경우에는 alerts-check 로 점검하세요. PC, 네트워크 또는 Grafana 전체 중단은 외부 감시가 필요합니다.

규칙 평가 OK는 쿼리가 성공했다는 의미입니다. inactive는 정상 대기, pending은 지속 시간 확인 중, firing은 발생 상태입니다. 테스트 전송은 연락처 경로만 확인합니다. 장애 발생과 복구 알림은 별도 검증해야 합니다. 점검 시 Alert rules → Bond Operations 35 에서 해당 규칙을 일시 중지할 수 있습니다. 규칙을 삭제해도 업무 이력은 유지됩니다.
