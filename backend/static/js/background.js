for (const box of document.querySelectorAll('[data-background-url]')) {
  const button = box.querySelector('button');
  const output = box.querySelector('[role="status"]');
  const token = box.querySelector('[name=csrfmiddlewaretoken]').value;
  const pollInterval = 2000;
  let timer;
  let loading = false;
  let waiting = false;

  // 숨긴 탭에서는 분석을 계속하되 상태 확인만 멈춥니다.
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) clearTimeout(timer);
    else if (waiting && !loading) refresh();
  });

  async function refresh(start = false) {
    clearTimeout(timer);
    loading = true;
    button.disabled = true;
    const options = {cache: 'no-store'};
    if (start) {
      options.method = 'POST';
      options.body = new URLSearchParams({csrfmiddlewaretoken: token, action: 'compare_original'});
      output.textContent = '작업 등록 중…';
    }
    try {
      const response = await fetch(box.dataset.backgroundUrl, options);
      if (response.redirected || response.status === 404 || response.status === 403) {
        waiting = false;
        output.textContent = '로그인, 담당 권한 또는 원본을 확인하세요.';
        return;
      }
      const data = await response.json();
      if (data.status === 'QUEUED' || data.status === 'RUNNING') {
        waiting = true;
        const step = data.status === 'QUEUED' ? '분석 대기 중' : '원본 분석 중';
        output.textContent = step + ' · 다른 채권을 조회한 뒤 이 화면으로 돌아오셔도 됩니다.';
        if (!document.hidden) timer = setTimeout(refresh, pollInterval);
        return;
      }
      const labels = {DONE:'비교 완료', REVIEW:'확인 필요', FAILED:'실패'};
      if (data.status === 'IDLE') {
        output.textContent = waiting ? '작업이 만료되었습니다. 다시 실행하세요.' : '원본과 승인값을 변경하지 않습니다.';
      } else {
        output.textContent = (labels[data.status] ? labels[data.status] + ' · ' : '') + data.message;
      }
      waiting = false;
      button.disabled = false;
    } catch {
      waiting = false;
      output.textContent = '서버 연결을 확인한 뒤 다시 시도하세요.';
      button.disabled = false;
    } finally {
      loading = false;
    }
  }
  button.addEventListener('click', () => refresh(true));
  refresh();
}
