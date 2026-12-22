# STEP 35-3 · Discord 알림 지연 단축

STEP 35-1과 동일한 Grafana Bond Operations 35 폴더의 bond-health 전용 그룹에 적용합니다. 기존 웹훅과 전역 정책은 그대로 둡니다. 재시작이 필요하지 않습니다.

    bash bond-docker.sh alerts-timing
    bash bond-docker.sh alerts-fast
    sleep 30
    bash bond-docker.sh alerts-check

alerts-timing은 저장된 설정을 조회합니다. 기본값 표시는 규칙별로 별도 지정한 값이 없다는 뜻입니다. alerts-fast는 5개 규칙이 모두 inactive ok일 때만 그룹 단위로 갱신합니다. 설정 중에는 Grafana에서 동시에 편집하지 마세요. 최초 백업은 ~/.config/bond-step29/before-fast-35.json 에 시간 설정만 저장합니다.

- 평가 간격 10초로 변경. 기존 60초였다면 이 그룹의 쿼리 실행 빈도는 6배입니다.
- 워커만 조건 유지 20초로 변경. 75초 응답 만료와 30초 주기 워커 점검은 유지합니다.
- 5개 규칙 최초 발송 대기 10초, 그룹 변경 확인 간격 30초. 같은 장애의 반복 통보 주기는 유지합니다.
- 10초 내 해소된 발송 대기 알림은 생략될 수 있습니다. 일시적 응답 지연이 알림으로 이어질 가능성이 이전보다 높아집니다.
- 규칙이 저장됐다는 메시지는 실제 Discord 도착 시간 측정과 구분하세요. 이전 수동 워커 복구 실험은 진행 중인 업무가 없을 때만 하세요.

원상 복구는 bash bond-docker.sh alerts-restore 로 합니다. 기존 백업의 시간 값을 복원하며 다른 규칙 속성과 수신처는 현재 설정을 유지합니다. 5개 규칙의 UID 및 조건과 수신처가 맞지 않으면 작업을 보류합니다. Grafana 볼륨 초기화 또는 규칙을 다시 만든 경우에는 적용값을 다시 점검하세요.
