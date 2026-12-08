// On narrow screens every data table turns into stacked rows: label on the left, value on the right. No sideways scrolling.
export function stackTables(root = document) {
  root.querySelectorAll("table.data").forEach(t => {
    const rows = [...t.rows];
    const head = rows.find(r => r.querySelector("th"));
    if (!head) return;
    const labels = [...head.cells].map(c => c.textContent.trim());
    if (labels.length < 3) return;
    t.classList.add("stack");
    rows.forEach(r => { if (r === head) return; [...r.cells].forEach((c, i) => { if (!c.dataset.label && labels[i]) c.dataset.label = labels[i]; }); });
  });
}
