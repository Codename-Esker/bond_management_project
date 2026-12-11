const form = document.querySelector("#capture-form");
const input = form.elements.image;
const preview = document.querySelector("#capture-preview");
const statusText = document.querySelector("#capture-status");
let previewUrl;

function showImage() {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    const file = input.files[0];
    preview.hidden = !file;
    if (file) {
        previewUrl = URL.createObjectURL(file);
        preview.src = previewUrl;
        statusText.textContent = file.name + " · 저장 전";
    } else {
        preview.removeAttribute("src");
        statusText.textContent = "";
    }
}

input.addEventListener("change", showImage);
form.addEventListener("paste", (event) => {
    const file = Array.from(event.clipboardData.items)
        .find(item => item.kind === "file" && item.type.startsWith("image/"))?.getAsFile();
    if (!file) return;
    event.preventDefault();
    const transfer = new DataTransfer();
    transfer.items.add(file);
    input.files = transfer.files;
    showImage();
});
