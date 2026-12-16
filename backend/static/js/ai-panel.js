const planKeys = {'월 변제금':'monthly','변제횟수':'count','총 변제예정액':'total'};
const shareKeys = {'채권자명':'company','채권번호':'number','원금':'principal','이자':'interest',
                   '월 변제금':'share_monthly','변제횟수':'share_count','총 배정액':'share_total'};
const compact = value => String(value || '').replace(/\s/g, '');

for (const panel of document.querySelectorAll('.ai-panel')) {
  const find = selector => panel.querySelector(selector);
  const out = find('.ai-output'), text = find('textarea'), copy = find('[data-copy]');
  const controls = panel.querySelectorAll('input,textarea,button');
  const field = key => document.getElementById('id_' + key);
  function clear() {
    out.replaceChildren();
    if (copy) copy.hidden = true;
  }
  panel.addEventListener('input', clear);

  function render(data) {
    clear();
    if (data.text !== undefined) {
      text.value = data.text;
      out.append(data.methods.length + '쪽 추출 · 원문을 대조한 후 분석하세요.');
      if (data.empty_pages.length) out.append(' 문자가 없는 쪽 '+data.empty_pages.join(', '));
      return;
    }
    const rules = data.rules || data;
    if (data.message) out.append(data.message+'\n');
    if (!rules.fields) return;
    out.append(rules.document_type + (rules.amount_check ? ' · 검산 '+rules.amount_check : ''));
    if (rules.source) out.append('\n선택한 원문 '+rules.line+'행\n'+rules.source);
    const table = document.createElement('table');
    const headings = table.createTHead().insertRow();
    for (const name of ['항목','규칙',...(data.ai ? ['Qwen'] : [])]) {
      const th = document.createElement('th');
      th.textContent = name;
      headings.append(th);
    }
    const body = table.createTBody();
    for (const [name,value] of Object.entries(rules.fields)) {
      const row = body.insertRow();
      if (value == null || data.review?.includes(name)) row.className = 'check';
      for (const v of [name,value,...(data.ai ? [data.ai[name]] : [])]) {
        row.insertCell().textContent = typeof v === 'number'
          ? v.toLocaleString('ko-KR') + (name === '변제횟수' ? '회' : '원') : v ?? '미확인';
      }
    }
    out.append(table);
    if (data.ai) out.append('생성 '+data.seconds+'초 · '+(data.reused?'모델 재사용':'첫 로딩')+'\n');
    if (!copy || !data.ai) return;
    const share = rules.document_type === '당사 채권 배정';
    if (!share && rules.document_type !== '변제계획서') return;
    const reference = compact(panel.dataset.reference);
    const cases = text.value.split('\n').map(compact).filter(s=>s.startsWith('사건번호'));
    if (!reference || cases.length !== 1 || cases[0].replace(/^사건번호[:：]?/,'') !== reference ||
        (!share && (rules.fields['사건번호'] !== reference || data.ai['사건번호'] !== reference))) {
      out.append('등록 사건번호와 원문을 확인하세요. 자동 채우기가 제한됩니다.');
      return;
    }
    const keys = share ? shareKeys : planKeys;
    if (Object.keys(keys).some(k=>rules.fields[k]==null || rules.fields[k]!==data.ai[k]) ||
        rules.amount_check !== '일치') {
      out.append('누락 또는 불일치 항목이 있어 직접 대조해 주세요.');
      return;
    }
    copy.hidden = false;
    copy.onclick = () => {
      for (const [label,key] of Object.entries(keys)) {
        if (field(key).value && field(key).value !== String(rules.fields[label])) {
          out.append('기존 값과 다릅니다. 입력값을 유지합니다.');
          return;
        }
      }
      for (const [label,key] of Object.entries(keys)) {
        if (!field(key).value) field(key).value = rules.fields[label];
      }
      field('checked').checked = false;
      copy.hidden = true;
      out.append('입력칸에 반영했습니다. 원본 대조 후 검토를 완료하세요.');
    };
  }

  for (const button of panel.querySelectorAll('[data-mode]')) {
    button.onclick = async () => {
      const mode = button.dataset.mode;
      clear();
      if (mode !== 'extract' && !text.value.trim()) {
        out.append('먼저 등록 원문을 추출하거나 텍스트를 입력하세요.');
        return;
      }
      if (mode === 'extract' && text.value && !confirm('입력문을 다시 추출한 내용으로 교체할까요?')) return;
      const params = new URLSearchParams({mode});
      for (const input of panel.querySelectorAll('input,textarea')) {
        if (input.type !== 'checkbox' || input.checked) params.set(input.name,input.value);
      }
      controls.forEach(c=>c.disabled=true);
      out.append('처리 중…');
      try {
        const response = await fetch(panel.dataset.url,{method:'POST',body:params});
        if (response.redirected || !response.headers.get('content-type')?.includes('application/json')) {
          out.textContent = '로그인 상태와 담당 권한을 확인하세요.';
          return;
        }
        render(await response.json());
      } catch {
        out.textContent = '분석 요청에 실패했습니다. 수동 검토는 계속할 수 있습니다.';
      } finally {
        controls.forEach(c=>c.disabled=false);
      }
    };
  }
}
