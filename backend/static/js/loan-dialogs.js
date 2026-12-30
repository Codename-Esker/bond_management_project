document.addEventListener("click", (event) => {
    const reveal = event.target.closest("[data-field]");
    if (reveal) return revealValue(reveal);
    const dial = event.target.closest("[data-dial]");
    if (dial) return dialCustomer(dial);
    const opener = event.target.closest("[data-open]");
    if (opener) {
        const dialog = document.getElementById(opener.dataset.open);
        hideValue();
        dialog.showModal();
        if (dialog.id === "edit-dialog") editCustomer(dialog);
        if (dialog.classList.contains("report-popup")) loadReport(dialog.querySelector(".report-body"));
    }
    if (event.target.closest("[data-close]")) {
        const dialog = event.target.closest("dialog");
        if (dialog.matches("#edit-dialog, #call-dialog")) clearDialog(dialog);
        dialog.close();
    }
});
document.addEventListener("cancel", (event) => {
    const dialog = event.target;
    if (dialog.matches("#edit-dialog, #call-dialog")) clearDialog(dialog);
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

// 한 번에 한 항목만 표시합니다. 요청 취소 시 마스킹된 문자열만 복원합니다.
let activeReveal;
let revealTimer;
let privateRequest;

function hideValue() {
    clearTimeout(revealTimer);
    if (!activeReveal) return;
    const {button, masked, controller} = activeReveal;
    controller.abort();
    button.previousElementSibling.textContent = masked;
    button.setAttribute("aria-pressed", "false");
    activeReveal = null;
}

function clearDialog(dialog) {
    privateRequest?.abort();
    privateRequest = null;
    dialog.querySelector("[data-fields]")?.replaceChildren();
    dialog.querySelector("[role=status]").textContent = "";
    if (dialog.id === "edit-dialog") dialog.querySelector("[type=submit]").disabled = true;
    else dialog.querySelector("[data-dial]").disabled = false;
}

function resetCustomerPrivacy() {
    hideValue();
    document.querySelectorAll("#edit-dialog, #call-dialog").forEach(dialog => {
        clearDialog(dialog);
        dialog.close();
    });
}
window.addEventListener("pagehide", resetCustomerPrivacy);
window.addEventListener("popstate", resetCustomerPrivacy);
document.addEventListener("visibilitychange", () => {
    if (document.hidden) hideValue();
});

function privatePost(url, body, signal) {
    return fetch(url, {
        method: "POST", body, signal, cache: "no-store", redirect: "error",
        headers: {
            "X-CSRFToken": document.querySelector("#edit-dialog [name=csrfmiddlewaretoken]").value,
            "X-Customer-Form": "1"
        }
    });
}

async function revealValue(button) {
    const same = activeReveal?.button === button;
    hideValue();
    if (same) return;
    const panel = button.closest("[data-values]");
    const status = panel.querySelector("[role=status]");
    status.textContent = "";
    const output = button.previousElementSibling;
    const controller = new AbortController();
    activeReveal = {button, masked: output.textContent, controller};
    button.setAttribute("aria-pressed", "true");
    try {
        const response = await privatePost(panel.dataset.values,
            new URLSearchParams({field: button.dataset.field}), controller.signal);
        if (!response.ok) throw new Error();
        const {value} = await response.json();
        if (controller.signal.aborted || !button.isConnected) return;
        output.textContent = value;
        revealTimer = setTimeout(hideValue, 30000);
    } catch {
        if (controller.signal.aborted) return;
        hideValue();
        status.textContent = "확인할 수 없습니다. 로그인 및 담당 권한을 확인하세요.";
    }
}

document.addEventListener("submit", event => {
    if (!event.target.matches("#edit-dialog form")) return;
    event.preventDefault();
    editCustomer(event.target.closest("dialog"), true);
});

async function editCustomer(dialog, save = false) {
    const form = dialog.querySelector("form");
    const submit = form.querySelector("[type=submit]");
    const status = form.querySelector("[role=status]");
    privateRequest?.abort();
    privateRequest = new AbortController();
    const {signal} = privateRequest;
    submit.disabled = true;
    status.textContent = save ? "저장 중…" : "조회 중…";
    try {
        // 공동 고객의 다른 변경을 덮어쓰지 않도록 수정한 필드만 전송합니다.
        const data = new FormData();
        if (save) {
            for (const input of form.querySelectorAll("[data-fields] input")) {
                if (input.value !== input.defaultValue || input.hasAttribute("data-retry")) {
                    data.set(input.name, input.value);
                }
            }
        }
        const response = await privatePost(save ? form.action : dialog.dataset.url, data, signal);
        if (!response.ok) throw new Error();
        const html = await response.text();
        if (signal.aborted || !dialog.open || !dialog.isConnected) return;
        if (response.status === 204) {
            resetCustomerPrivacy();
            location.replace(form.dataset.detail);
            return;
        }
        const fields = form.querySelector("[data-fields]");
        fields.innerHTML = html;
        // 유효성 오류 후에도 앞서 수정한 다른 필드를 함께 재전송합니다.
        for (const input of fields.querySelectorAll("input")) {
            if (data.has(input.name)) input.setAttribute("data-retry", "");
        }
        status.textContent = "";
        submit.disabled = false;
        fields.querySelector("input")?.focus();
    } catch {
        if (!signal.aborted) status.textContent = "처리 결과를 확인할 수 없습니다. 창을 닫고 다시 조회하세요.";
    }
}

async function dialCustomer(button) {
    const dialog = button.closest("dialog");
    privateRequest?.abort();
    privateRequest = new AbortController();
    const {signal} = privateRequest;
    button.disabled = true;
    try {
        const response = await privatePost(button.dataset.dial, null, signal);
        if (!response.ok) throw new Error();
        const {number} = await response.json();
        if (signal.aborted || !dialog.open || !dialog.isConnected) return;
        if (!/^010[0-9]{8}$/.test(number)) throw new Error();
        clearDialog(dialog);
        dialog.close();
        location.assign("tel:" + number);
    } catch {
        if (!signal.aborted) dialog.querySelector("[role=status]").textContent = "발신 번호와 담당 권한을 확인하세요.";
    } finally {
        button.disabled = false;
    }
}
