document.addEventListener("click", (event) => {
    const opener = event.target.closest("[data-open]");
    if (opener) {
        const dialog = document.getElementById(opener.dataset.open);
        dialog.showModal();
        if (dialog.classList.contains("report-popup")) loadReport(dialog.querySelector(".report-body"));
    }
    if (event.target.closest("[data-close]")) event.target.closest("dialog").close();
});
document.addEventListener("close", (event) => {
    if (event.target.id === "edit-dialog") event.target.querySelector("form").reset();
}, true);
document.querySelector("dialog[data-initial]")?.showModal();

async function loadReport(body) {
    body.closest("dialog").scrollTop = 0;
    body.textContent = "조회 중…";
    try {
        const response = await fetch(body.dataset.url, {cache: "no-store"});
        if (response.redirected || !response.ok) throw new Error();
        body.innerHTML = await response.text();
    } catch {
        body.textContent = "조회할 수 없습니다. 로그인 상태와 채권 배정 여부를 확인하세요.";
    }
}
