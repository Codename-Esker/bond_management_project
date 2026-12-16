// 한국 날짜 기준. 연도가 없는 과거 날짜를 다음 해로 넘기지 않는다.
function promiseCandidate(text, today) {
    // 날짜와 금액이 붙어 경계가 불분명하거나 숫자가 끊어지면 직접 확인한다.
    const line = text.trim().replace(/(\d{1,2}[./-]\d{1,2})\s+(?=\d)/, "$1일");
    if (/\d\s+\d/.test(line) || /[월./-]\d{3}/.test(line)) return null;
    const match = line.replace(/\s+/g, "").match(/^(?:본인통화[,./:]?)?(오늘|금일|내일|익일|모레|(?:\d{4}[년./-])?\d{1,2}[월./-]\d{1,2}일?)(?:까지|에)?(\d{1,3}(?:,\d{3})+|\d+)(만원?|원)(?:을|를)?(?:입금|납부|납입|상환)(?:하기로함|하기로|약속함|약속|예정|확약)[.!]?$/);
    if (!match) return null;
    const [, when, money, unit] = match;
    const amount = Number(money.replaceAll(",", "")) * (unit.startsWith("만") ? 10000 : 1);
    if (!Number.isSafeInteger(amount) || amount < 1 || amount > 999999999999999) return null;
    const offset = {오늘:0, 금일:0, 내일:1, 익일:1, 모레:2}[when];
    let date;
    if (offset !== undefined) {
        date = new Date(Date.parse(today) + offset * 86400000).toISOString().slice(0,10);
    } else {
        const parts = when.match(/\d+/g);
        if (parts.length === 2) parts.unshift(today.slice(0,4));
        date = parts.map(x => x.padStart(2,"0")).join("-");
        if (date < today || !Number.isFinite(Date.parse(date)) ||
            new Date(date).toISOString().slice(0,10) !== date) return null;
    }
    return {date, amount};
}

document.addEventListener("input", event => {
    const form = event.target.closest("#calls form");
    if (!form) return;
    const fields = form.elements;
    const box = form.querySelector(".promise");
    const status = box.querySelector("[role=status]");
    const check = fields.confirm_promise;
    const day = fields.promise_date, money = fields.promise_amount;
    if (event.target !== check) check.checked = false;
    day.required = money.required = check.checked;
    if (event.target === fields.body) {
        const today = new Date(Date.now() + 9 * 3600000).toISOString().slice(0,10);
        day.min = today;
        const result = promiseCandidate(fields.body.value, today);
        day.value = result?.date || "";
        money.value = result?.amount || "";
        if (result) {
            box.open = true;
            status.textContent = result.date + " · " + result.amount.toLocaleString("ko-KR") + "원 제안 · 원문과 대조하세요.";
        } else {
            status.textContent = "자동 제안 없음 · 약속이 있다면 직접 입력하세요.";
        }
    } else if (event.target !== check) {
        status.textContent = "직접 입력한 날짜와 금액을 확인하세요.";
    }
    form.querySelector("button").textContent = check.checked ? "상담 및 약속 등록" : "상담등록";
});

document.addEventListener("invalid", event => {
    const box = event.target.closest("#calls .promise");
    if (box) box.open = true;
}, true);
