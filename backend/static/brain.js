/**
 * Small UI helpers for the search-first landing page.
 */
(function () {
  "use strict";

  function ask(question) {
    document.dispatchEvent(new CustomEvent("aldente:ask", { detail: { question } }));
  }

  function initPresetQuestions() {
    document.querySelectorAll(".preset-question[data-question]").forEach((button) => {
      button.addEventListener("click", () => ask(button.dataset.question || button.textContent || ""));
    });
  }

  function initMenu() {
    const toggle = document.getElementById("menu-toggle");
    const menu = document.getElementById("main-menu");
    if (!toggle || !menu) return;

    function setOpen(open) {
      menu.classList.toggle("is-open", open);
      toggle.classList.toggle("is-open", open);
      toggle.setAttribute("aria-expanded", String(open));
    }

    toggle.addEventListener("click", (e) => {
      e.stopPropagation();
      setOpen(!menu.classList.contains("is-open"));
    });

    document.addEventListener("click", (e) => {
      if (menu.classList.contains("is-open") && !menu.contains(e.target) && e.target !== toggle) {
        setOpen(false);
      }
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") setOpen(false);
    });
  }

  function initLogoStagger() {
    document.querySelectorAll(".pasta-letter").forEach((letter, index) => {
      letter.style.setProperty("--i", index);
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    initPresetQuestions();
    initMenu();
    initLogoStagger();
  });
})();
