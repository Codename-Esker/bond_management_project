# STEP 34-1 · 채권관리 AI 문서 분석 대시보드

STEP 33-5 적용 후 WSL의 프로젝트 폴더에서 실행합니다. PostgreSQL, GPU와 단일 워커를 사용합니다.

1. bash bond-docker.sh grafana 로 전체 서비스를 시작합니다. 첫 실행에는 Grafana 이미지 다운로드가 필요합니다.
2. http://127.0.0.1:3000/d/bond-ai/overview 에서 admin으로 로그인합니다. WSL에서 cut -d= -f2- ~/.config/bond-step29/grafana.env 로 초기 암호를 확인합니다. 화면 공유 또는 로그 전달 시 암호를 가리세요.
3. bash bond-docker.sh grafana-check 로 대시보드 등록 및 Grafana를 통한 수집 대상 4개의 응답을 확인합니다. bash bond-docker.sh pipeline 과 패널 수치를 비교하세요.
4. 이후 start, health, stop, restart에 Grafana가 포함됩니다. Grafana만 다시 검사할 때는 grafana-check 를 사용하세요.

로컬 3000 포트는 Grafana 전용입니다. 관리자 암호는 최초 생성 후 보관하세요. Grafana에서 변경한 경우 위 파일의 GF_SECURITY_ADMIN_PASSWORD 값도 일치시켜야 자동 인증 검사가 동작합니다. 파일을 삭제하거나 공유하지 마세요. 기존 Grafana 데이터 볼륨에는 초기 암호 설정이 재적용되지 않습니다.

상단 수치는 현재 값입니다. 하단 그래프는 기본 최근 1시간이며 10초마다 갱신합니다. M01, M02, M04, M06은 DB 누계 기준입니다. M05는 AI 프로세스 시작 이후 성공한 추론의 평균으로 모델 로딩을 제외합니다. 최근 5분 종료 건수에는 REVIEW도 포함하며 실패율의 분자에는 FAILED만 들어갑니다. 측정 전과 수집 오류는 따로 표시됩니다. 대시보드 원본은 docker/grafana/overview.json 에 있습니다.

이전 웹 종료 동작은 유지합니다. stop 이후 docker inspect -f '{{.State.ExitCode}} {{.State.OOMKilled}}' bond_step29-web-1 로 직전 종료 상태를 확인할 수 있습니다.
