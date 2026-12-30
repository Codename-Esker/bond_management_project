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
document.addEventListener("close", ({target}) => {
    if (target.matches("#edit-dialog:not([open])") && (editDraft || target.querySelector("[data-fields] input"))) {
        clearDialog(target);
    }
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
let editDraft = null;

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
    editDraft = null;
    delete dialog.dataset.saving;
    const fields = dialog.querySelector("[data-fields]");
    if (fields) {
        fields.replaceChildren();
        fields.inert = false;
    }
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
    const dialog = document.querySelector("#edit-dialog[open]");
    if (!dialog) return;
    if (document.hidden) {
        // 원본 폼은 제거하고 사용자가 수정한 값만 복귀할 때까지 보관합니다.
        const fields = dialog.querySelector("[data-fields]");
        if (fields.childElementCount) editDraft = changedFields(dialog);
        fields.replaceChildren();
        dialog.querySelector("[type=submit]").disabled = true;
        if (!dialog.dataset.saving) privateRequest?.abort();
    } else if (!dialog.dataset.saving) {
        editCustomer(dialog);
    }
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

function changedFields(dialog) {
    const data = new FormData();
    for (const input of dialog.querySelectorAll("[data-fields] input")) {
        if (input.value !== input.defaultValue || input.hasAttribute("data-retry")) {
            data.set(input.name, input.value);
        }
    }
    return data;
}

async function editCustomer(dialog, save = false) {
    if (document.hidden || dialog.dataset.saving) return;
    const form = dialog.querySelector("form");
    const fields = form.querySelector("[data-fields]");
    const submit = form.querySelector("[type=submit]");
    const status = form.querySelector("[role=status]");
    if (save && submit.disabled) return;
    privateRequest?.abort();
    privateRequest = new AbortController();
    const {signal} = privateRequest;
    submit.disabled = true;
    status.textContent = save ? "저장 중…" : "조회 중…";
    const data = save ? changedFields(dialog) : null;
    if (save) {
        dialog.dataset.saving = "1";
        fields.inert = true;
    }
    try {
        const response = await privatePost(save ? form.action : dialog.dataset.url, data, signal);
        if (!response.ok) throw new Error();
        const html = await response.text();
        if (signal.aborted || !dialog.open || !dialog.isConnected) return;
        if (response.status === 204) {
            resetCustomerPrivacy();
            location.replace(form.dataset.detail);
            return;
        }
        // 탭 전환 중 저장이 거부되면 이전 응답의 원본 대신 새 권한으로 폼을 조회합니다.
        if (document.hidden || (save && editDraft)) return;
        fields.innerHTML = html;
        for (const input of fields.querySelectorAll("input")) {
            if (data?.has(input.name)) input.setAttribute("data-retry", "");
            if (editDraft?.has(input.name)) input.value = editDraft.get(input.name);
        }
        status.textContent = editDraft && Array.from(editDraft).length ? "작성 중인 내용을 복원했습니다. 확인 후 저장하세요." : "";
        editDraft = null;
        submit.disabled = false;
        fields.querySelector("input")?.focus();
    } catch {
        if (!signal.aborted) status.textContent = "처리 결과를 확인할 수 없습니다. 로그인 및 담당 권한을 확인하세요.";
    } finally {
        if (save && !signal.aborted) {
            delete dialog.dataset.saving;
            fields.inert = false;
            if (editDraft && !document.hidden) editCustomer(dialog);
        }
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
