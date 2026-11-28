// Theme (light / dark, remembered) and tabs. No frameworks needed.
(function () {
  const root = document.documentElement;
  const saved = localStorage.getItem("theme");
  const prefersDark = window.matchMedia("(prefers-color-scheme: dark)").matches;
  root.dataset.theme = saved || (prefersDark ? "dark" : "light");

  document.addEventListener("DOMContentLoaded", () => {
    const toggle = document.querySelector("[data-theme-toggle]");
    const label = () => toggle && (toggle.querySelector("span").textContent =
      root.dataset.theme === "dark" ? "Light mode" : "Dark mode");
    label();
    toggle && toggle.addEventListener("click", () => {
      root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
      localStorage.setItem("theme", root.dataset.theme);
      label();
    });

    // Tabs: <div data-tabs> with .tab[data-tab=x] buttons and .tab-panel[data-panel=x]
    document.querySelectorAll("[data-tabs]").forEach((group) => {
      const show = (name) => {
        group.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.dataset.tab === name));
        group.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.dataset.panel === name));
      };
      group.querySelectorAll(".tab").forEach((t) => t.addEventListener("click", () => show(t.dataset.tab)));
    });

    // Keep the live timeline scrolled to the newest entry
    const tl = document.querySelector(".timeline[data-autoscroll]");
    if (tl) tl.scrollTop = tl.scrollHeight;
  });
})();
