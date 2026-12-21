const ORDER = ["system", "light", "dark"];
const KEY = "exposure-theme";

function read() {
  try {
    const stored = window.localStorage.getItem(KEY);
    return ORDER.includes(stored) ? stored : "system";
  } catch {
    return "system";
  }
}

export function initTheme(button) {
  let mode = read();
  const apply = () => {
    if (mode === "system") document.documentElement.removeAttribute("data-theme");
    else document.documentElement.setAttribute("data-theme", mode);
    button.textContent = `Theme: ${mode}`;
  };
  button.addEventListener("click", () => {
    mode = ORDER[(ORDER.indexOf(mode) + 1) % ORDER.length];
    try {
      window.localStorage.setItem(KEY, mode);
    } catch {
      // Storage may be unavailable; the choice then lasts for this page only.
    }
    apply();
  });
  apply();
}
