// Language tabs for the plan summary. Switching a tab submits a POST that generates the summary
// for that language if it is not cached yet, then reloads the page in that language. Without JS the
// forms still work as plain submits; this only adds a "Generating..." cue and prevents double clicks.
(function () {
  "use strict";

  var nav = document.querySelector(".lang-tabs");
  if (!nav) return;

  var forms = nav.querySelectorAll(".lang-tab-form");
  if (!forms.length) return;

  function busyLabel() {
    // The page is server-rendered per language; this literal is a short, neutral fallback cue only.
    return nav.getAttribute("data-busy-label") || "Generating\u2026";
  }

  Array.prototype.forEach.call(forms, function (form) {
    form.addEventListener("submit", function () {
      var button = form.querySelector("button");
      if (button) {
        button.disabled = true;
        button.setAttribute("aria-busy", "true");
      }
      // Disable the other tabs and the inline generate button so one click can't fire twice.
      Array.prototype.forEach.call(nav.querySelectorAll("button"), function (other) {
        other.disabled = true;
      });
      var status = document.getElementById("lang-tab-status");
      if (status) status.textContent = busyLabel();
    });
  });
})();
