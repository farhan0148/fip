// Interface language for scripts. The page puts the translations this site's scripts use into the body's
// data-i18n attribute (see app/i18n.py), so no inline script is needed. tr("English text") returns the
// translation, or the English text if there is none. tr("{n} plans", {n: 3}) fills placeholders.
(function () {
  "use strict";
  var table = {};
  try {
    table = JSON.parse(document.body.getAttribute("data-i18n") || "{}") || {};
  } catch (e) {
    table = {};
  }
  window.tr = function (text, values) {
    var out = Object.prototype.hasOwnProperty.call(table, text) ? table[text] : text;
    if (values) {
      out = out.replace(/\{(\w+)\}/g, function (whole, name) {
        return Object.prototype.hasOwnProperty.call(values, name) ? String(values[name]) : whole;
      });
    }
    return out;
  };
  window.uiLang = document.documentElement.getAttribute("data-ui-lang") || "en";
})();
