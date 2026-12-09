// Google's sign-in page, as Valor's own Chrome sees it (core/signin.py):
// `step` (bridges/meet/google.py `Step`, or null to only read) done, then
// what the page shows. Run by chrome.scripting in the extension's isolated
// world, so the page's scripts never see `value`; it makes no request.
// A field is filled only when it is the one shown, and checked filled
// after, so a value never lands in a field drawn late (2026-12-09).
(step, value) => {
  const FIELDS = {
    email: "input[name=identifier], input[type=email]",
    password: "input[name=Passwd], input[type=password]",
    otp: "input[name=totpPin], input[type=tel]",
  };
  const CLICKABLE = "button, [role=button], [role=link], a, li[data-identifier], div[data-email]";
  const BOXES = "input[type=checkbox], [role=checkbox]";
  const shown = (e) => {
    const r = e.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && getComputedStyle(e).visibility !== "hidden" && !e.closest("[aria-hidden=true]");
  };
  const text = (e) => (e.innerText || e.getAttribute("aria-label") || e.value || "").trim().replace(/\s+/g, " ");
  const label = (e) =>
    (e.getAttribute("aria-label") || (e.closest("label") && e.closest("label").innerText) ||
      (e.id && document.querySelector(`label[for="${e.id}"]`)?.innerText) || text(e)).trim();
  const ticked = (e) => (e.matches("input") ? e.checked : e.getAttribute("aria-checked") === "true");
  const all = (sel) => [...document.querySelectorAll(sel)].filter(shown);
  const field = (key) => all(FIELDS[key])[0];
  const clickable = () => all(CLICKABLE).filter((e) => text(e) && text(e).length <= 120);
  const next = () => clickable().find((e) => /^(Next|Continue)$/i.test(text(e)));
  let acted = false;
  if (step && step.do === "fill") {
    const e = field(step.target);
    if (e && value) {
      e.focus();
      if (document.activeElement === e) {
        e.select();
        document.execCommand("insertText", false, value);
        if (e.value !== value) {
          Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(e, value);
          e.dispatchEvent(new Event("input", { bubbles: true }));
        }
        if (e.value === value && next()) {
          next().click();
          acted = true;
        }
      }
    }
  } else if (step && step.do === "click") {
    const re = new RegExp(step.target, "i");
    const e = clickable().find((b) => re.test(text(b)));
    if (e) { e.click(); acted = true; }
  } else if (step && step.do === "account") {
    const e = clickable().find((b) => text(b).toLowerCase().includes(step.target));
    if (e) { e.click(); acted = true; }
  } else if (step && step.do === "check") {
    const e = all(BOXES).find((b) => !ticked(b) && label(b) === step.target);
    if (e) { e.click(); acted = true; }
  }
  return {
    acted,
    host: location.hostname,
    path: location.pathname,
    title: document.title,
    fields: Object.keys(FIELDS).filter((k) => field(k)),
    buttons: clickable().map(text),
    boxes: all(BOXES).filter((b) => !ticked(b)).map(label),
  };
}
