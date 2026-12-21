// DOM construction helpers. Data is only ever written through textContent /
// setAttribute, never parsed as markup.
export function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attrs)) {
    if (value === null || value === undefined || value === false) continue;
    if (name === "class") node.className = value;
    else if (name.startsWith("on") && typeof value === "function") node.addEventListener(name.slice(2), value);
    else node.setAttribute(name, value === true ? "" : String(value));
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

export function replace(node, ...children) {
  node.replaceChildren(...children.flat().filter(Boolean));
}

export function notice(text, kind = "") {
  return el("p", { class: `notice ${kind}`.trim() }, text);
}

export function skeleton(rows = 4) {
  return el("div", { class: "skeleton", "aria-label": "Loading" },
    Array.from({ length: rows }, () => el("span")));
}

export function field(id, labelText, control, grow = false) {
  control.id = id;
  return el("div", { class: grow ? "field grow" : "field" }, el("label", { for: id }, labelText), control);
}

// columns: [{ label, numeric, render(row) -> Node|string }]
export function table(caption, columns, rows) {
  const head = el("tr", {}, columns.map((c) => el("th", { scope: "col", class: c.numeric ? "num" : null }, c.label)));
  const body = rows.map((row) => el("tr", {}, columns.map((c) =>
    el("td", { "data-label": c.label, class: c.numeric ? "num" : null }, c.render(row)))));
  return el("table", {}, el("caption", {}, caption), el("thead", {}, head), el("tbody", {}, body));
}

// Disables the control for the duration of a request so it cannot double-submit.
export async function whileBusy(button, task) {
  if (button.disabled) return undefined;
  button.disabled = true;
  button.setAttribute("aria-busy", "true");
  try {
    return await task();
  } finally {
    button.disabled = false;
    button.removeAttribute("aria-busy");
  }
}
