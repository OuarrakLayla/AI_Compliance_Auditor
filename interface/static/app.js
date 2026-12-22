/* AI Compliance Auditor — Interactions UI légères (sans dépendance) */
(function () {
  "use strict";

  // Menu latéral mobile
  document.addEventListener("click", function (ev) {
    const toggle = ev.target.closest("[data-toggle-nav]");
    if (toggle) {
      document.body.classList.toggle("nav-open");
      return;
    }
    if (document.body.classList.contains("nav-open") && !ev.target.closest("aside.sidebar")) {
      document.body.classList.remove("nav-open");
    }

    // Onglets du panneau droit de l'Assistant (Trace / Obligations / Sources)
    const tabBtn = ev.target.closest("[data-wb-tab]");
    if (tabBtn) {
      const target = tabBtn.getAttribute("data-wb-tab");
      const root = tabBtn.closest("#droite") || document;
      root.querySelectorAll("[data-wb-tab]").forEach(function (b) {
        const active = b === tabBtn;
        b.classList.toggle("active", active);
        b.setAttribute("aria-selected", active ? "true" : "false");
      });
      root.querySelectorAll("[data-wb-panel]").forEach(function (p) {
        p.hidden = p.getAttribute("data-wb-panel") !== target;
      });
    }
  });

  window.ComplianceUI = {
    echapper: function (texte) {
      const div = document.createElement("div");
      div.textContent = texte == null ? "" : String(texte);
      return div.innerHTML;
    },
    formaterCompteur: function (n) {
      return n + (n > 1 ? " caractères" : " caractère");
    }
  };
})();
