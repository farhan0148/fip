// Coverage chat. Tapping an answer is saved at once with no AI. Only a typed reply makes the server read it (once).
// The map and the "what I know" list are redrawn from the server's answer after every turn.
(function () {
  "use strict";
  var root = document.getElementById("discover");
  if (!root) return;
  var state = JSON.parse(document.getElementById("discover-state").textContent);
  var log = document.getElementById("chat-log"), input = document.getElementById("chat-input");
  var body = document.getElementById("profile-body"), confirmForm = document.getElementById("confirm-form");
  var mapRoot = document.getElementById("coverage-map");
  var busy = false, draft = "";

  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; }

  function post(payload) {
    if (busy) return;
    busy = true;
    if (payload.bubble) log.appendChild(el("p", "bubble me", payload.bubble));
    var wait = el("p", "bubble ai thinking", "\u2026"); wait.id = "thinking"; log.appendChild(wait);
    log.scrollTop = log.scrollHeight;
    fetch(root.dataset.turnUrl, {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": root.dataset.csrf },
      body: JSON.stringify(payload)
    }).then(function (r) { return r.json().then(function (b) { return { ok: r.ok, body: b }; }); }).then(function (res) {
      busy = false;
      if (res.ok) { state = res.body; draft = ""; } else { state.error = res.body.error || tr("Something went wrong. Try again."); }
      render();
    }).catch(function () { busy = false; state.error = tr("I could not reach the server. Try again."); render(); });
  }

  function chip(label, onClick, cls) {
    var b = el("button", "chip-btn" + (cls ? " " + cls : ""), label);
    b.type = "button"; b.addEventListener("click", onClick); return b;
  }

  function renderInput() {
    input.textContent = "";
    var cur = state.current || {};
    if (cur.kind === "done") {
      input.appendChild(el("p", "small muted", tr("All done for now. Tap Change next to anything on the right to update it.")));
      return;
    }
    var chips = el("div", "chips");
    (cur.chips || []).forEach(function (c) {
      chips.appendChild(chip(c.label, function () {
        post({ kind: cur.kind === "confirm" ? "confirm" : "choice", value: c.value, bubble: c.label });
      }));
    });
    if (cur.kind === "choice") {
      chips.appendChild(chip(tr("Not sure"), function () { post({ kind: "choice", value: "__unsure__", bubble: tr("Not sure") }); }, "chip-unsure"));
      chips.appendChild(chip(tr("Finish with what we have"), function () { post({ kind: "finish" }); }, "chip-finish"));
    }
    input.appendChild(chips);
    var form = el("form", "chat-form");
    var field = el("input", "plain-input"); field.type = "text"; field.id = "chat-text"; field.maxLength = 300;
    field.setAttribute("aria-label", tr("Type your answer")); field.autocomplete = "off";
    field.placeholder = cur.kind === "confirm" ? tr("Or tell me what I got wrong") : tr("Or type it your own way");
    field.value = draft;
    field.addEventListener("input", function () { draft = field.value; });
    var send = el("button", "btn btn-primary", tr("Send")); send.type = "submit"; send.id = "chat-send";
    form.appendChild(field); form.appendChild(send);
    form.addEventListener("submit", function (e) {
      e.preventDefault();
      var text = field.value.trim(); if (!text) return;
      post({ kind: "text", text: text, bubble: text });
    });
    input.appendChild(form);
  }

  function renderProfile() {
    body.textContent = "";
    var p = state.profile || { confirmed: [], estimates: [], unknown: [], left: 0 };
    function section(title, items, empty, withChange) {
      body.appendChild(el("h3", "data-sub", title));
      if (!items.length) { body.appendChild(el("p", "small muted", empty)); return; }
      var ul = el("ul", "plain-list profile-list");
      items.forEach(function (it) {
        var li = el("li", "small");
        li.appendChild(el("strong", null, it.label + ": "));
        li.appendChild(document.createTextNode(it.value || tr("Not answered")));
        if (withChange && it.field) {
          var edit = el("button", "linklike", tr("Change")); edit.type = "button";
          edit.setAttribute("aria-label", tr("Change {item}", {item: it.label}));
          edit.addEventListener("click", function () { post({ kind: "edit", field: it.field }); });
          li.appendChild(document.createTextNode(" ")); li.appendChild(edit);
        }
        ul.appendChild(li);
      });
      body.appendChild(ul);
    }
    section(tr("You told me"), p.confirmed, tr("Nothing yet."), true);
    if (p.estimates.length) section(tr("Waiting for your OK"), p.estimates, "", false);
    if (p.unknown.length) section(tr("Not answered yet"), p.unknown, "", true);
    if (p.left) body.appendChild(el("p", "small muted", p.left === 1 ? tr("1 more question to go. You can finish any time.") : tr("{n} more questions to go. You can finish any time.", {n: p.left})));
    confirmForm.hidden = !state.finished;
  }

  function renderMap() {
    window.CoverageMap.render(mapRoot, state.map, {
      onChange: function (areaKey) {
        var field = { life: "q8", hospital: "c_hosp", critical_illness: "c_ci", disability: "c_dis", retirement: "c_ret", liability: "c_liab" }[areaKey];
        if (field) post({ kind: "edit", field: field });
      }
    });
  }

  function render() {
    log.textContent = "";
    (state.turns || []).forEach(function (t) { log.appendChild(el("p", "bubble " + t.who, t.text)); });
    if (state.error) { log.appendChild(el("p", "bubble ai error", state.error)); state.error = null; }
    log.scrollTop = log.scrollHeight;
    renderInput(); renderProfile(); renderMap();
  }
  render();
})();
