document.addEventListener("submit", async event => {
    const form = event.target;
    if (!form.matches("#calls form")) return;
    event.preventDefault();
    const box = form.closest("#calls");
    const status = box.querySelector("[data-call-status]");
    if (form.inert) return;
    form.inert = true;
    status.textContent = "상담을 등록하고 있습니다.";
    try {
        const response = await fetch(form.action, {
            method: "POST", body: new FormData(form), headers: {"X-Call-Form":"1"}
        });
        const doc = new DOMParser().parseFromString(await response.text(), "text/html");
        const next = doc.querySelector("#calls");
        if (!box.isConnected) return;
        if (!response.ok || !next || response.redirected || !next.querySelector("[data-call-status]")?.textContent.trim()) {
            status.textContent = "저장 결과를 확인하세요. 로그인 상태, 수신번호와 약속일·금액을 확인해 주세요.";
            return;
        }
        box.replaceWith(next);
        const url = new URL(location.href);
        url.searchParams.delete("calls");
        url.hash = "calls";
        history.replaceState(null, "", url);
        next.querySelector("article")?.scrollIntoView({block:"nearest"});
    } catch {
        status.textContent = "연결이 끊겼습니다. 다시 등록하기 전에 상담 이력을 확인하세요.";
    } finally {
        form.inert = false;
    }
});
