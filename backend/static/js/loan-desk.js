const desk = document.querySelector(".desk");
let pending;
let column = 0;
let direction = 1;
const korean = new Intl.Collator("ko", {numeric: true});

function sortLoans() {
    const table = desk.querySelector(".rail table");
    const body = table.tBodies[0];
    const rows = Array.from(body.rows);
    rows.sort((left, right) => {
        const a = left.cells[column].textContent.trim();
        const b = right.cells[column].textContent.trim();
        if (column >= 2) {
            const x = BigInt(a.replace(/[^0-9]/g, ""));
            const y = BigInt(b.replace(/[^0-9]/g, ""));
            return direction * (x < y ? -1 : x > y ? 1 : 0);
        }
        return direction * korean.compare(a, b);
    });
    body.append(...rows);
    table.querySelectorAll("th").forEach((header, index) => {
        if (index === column) header.setAttribute("aria-sort", direction === 1 ? "ascending" : "descending");
        else header.removeAttribute("aria-sort");
    });
}
sortLoans();

desk.addEventListener("click", async (event) => {
    const heading = event.target.closest("button[data-column]");
    if (heading) {
        const nextColumn = Number(heading.dataset.column);
        direction = nextColumn === column ? -direction : 1;
        column = nextColumn;
        sortLoans();
        return;
    }
    const link = event.target.closest(".rail tbody tr")?.querySelector("a");
    if (!link || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    pending?.abort();
    const controller = new AbortController();
    pending = controller;
    try {
        const response = await fetch(link.href, {signal: controller.signal, cache: "no-store"});
        const html = await response.text();
        const next = new DOMParser().parseFromString(html, "text/html").querySelector(".desk");
        if (controller.signal.aborted) return;
        if (!response.ok || !next) {
            location.assign(response.url);
            return;
        }
        const scroll = desk.querySelector("nav").scrollTop;
        desk.replaceChildren(...next.children);
        sortLoans();
        desk.querySelector("nav").scrollTop = scroll;
        desk.querySelector('[aria-current="page"]')?.focus({preventScroll: true});
        if (location.href !== link.href) history.pushState(null, "", link.href);
    } catch (error) {
        if (error.name !== "AbortError") location.assign(link.href);
    }
});
window.addEventListener("popstate", () => location.reload());
