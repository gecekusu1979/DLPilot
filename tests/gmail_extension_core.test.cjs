"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const core = require("../src/dlpilot/integrations/gmail_extension/core.js");

test("API addresses permit local HTTP but require HTTPS remotely", () => {
  assert.equal(core.normalizeApiBase("http://localhost:8000/").baseUrl, "http://localhost:8000");
  assert.equal(core.normalizeApiBase("http://127.0.0.1:8000").local, true);
  assert.equal(core.normalizeApiBase("https://dlp.example/api").baseUrl, "https://dlp.example/api");
  assert.throws(() => core.normalizeApiBase("http://dlp.example"), /HTTPS/);
  assert.throws(() => core.normalizeApiBase("https://user:pass@dlp.example"), /kullanıcı bilgisi/);
  assert.throws(() => core.normalizeApiBase("https://dlp.example?key=value"), /sorgu/);
});

test("Gmail English and Turkish send controls are recognized without matching unrelated actions", () => {
  assert.equal(core.isSendAction("Send (Ctrl-Enter)"), true);
  assert.equal(core.isSendAction("Gönder"), true);
  assert.equal(core.isSendAction("Send & archive"), true);
  assert.equal(core.isSendAction("Schedule send"), true);
  assert.equal(core.isSendAction("Save draft"), false);
  assert.equal(core.isSendAction("Send later"), false);
});

test("only an enforced allow decision permits the second send action", () => {
  assert.equal(core.isAllowed({ decision: "allow", enforced_decision: "allow" }), true);
  assert.equal(core.isAllowed({ decision: "allow", enforced_decision: "block" }), false);
  assert.equal(core.isAllowed({ decision: "allow", enforced_decision: "" }), false);
  assert.equal(core.isAllowed({ decision: "allow", mode: "monitor" }), false);
  assert.equal(core.isAllowed({ decision: "mask" }), false);
  assert.equal(core.isAllowed(null), false);
});

test("inspection defaults conservatively for unknown and external recipients", () => {
  const unknown = core.buildInspectPayload({ subject: "Report", body: "Text" }, []);
  assert.equal(unknown.recipient_external, true);
  assert.equal(unknown.recipient, "unspecified");
  assert.equal(unknown.mode, "enforce");
  assert.equal(unknown.write_audit, true);

  const mixed = core.buildInspectPayload({
    subject: "Report",
    body: "Text",
    recipients: ["Ana@corp.example", "outside@example.net"],
  }, ["corp.example"]);
  assert.equal(mixed.recipient_external, true);
  assert.equal(mixed.recipient, "ana@corp.example, outside@example.net");

  const internal = core.buildInspectPayload({
    subject: "",
    body: "Text",
    recipients: ["ana@corp.example"],
  }, ["@corp.example"]);
  assert.equal(internal.recipient_external, false);
  assert.throws(() => core.buildInspectPayload({ subject: "", body: "" }, []), /taranacak/);
  assert.throws(() => core.buildInspectPayload({ subject: "", body: "x".repeat(200001) }, []), /200.000/);
});
