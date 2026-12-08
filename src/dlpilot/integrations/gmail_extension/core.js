(function (root, factory) {
  "use strict";
  var core = factory();
  if (typeof module !== "undefined" && module.exports) {
    module.exports = core;
  }
  if (root) {
    root.DLPilotGmailCore = core;
  }
}(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  var MAX_TEXT_CHARS = 200000;
  var EMAIL_PATTERN = /[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}/ig;

  function isLoopback(hostname) {
    var host = String(hostname || "").toLowerCase().replace(/^\[|\]$/g, "");
    return host === "localhost" || host === "127.0.0.1" || host === "::1";
  }

  function normalizeApiBase(value) {
    var url;
    try {
      url = new URL(String(value || "").trim());
    } catch (error) {
      throw new Error("API adresi geçerli bir URL olmalı.");
    }
    if (url.username || url.password || url.search || url.hash) {
      throw new Error("API adresine kullanıcı bilgisi, sorgu veya parça eklenemez.");
    }
    var local = isLoopback(url.hostname);
    if (url.protocol !== "https:" && !(url.protocol === "http:" && local)) {
      throw new Error("Uzak API adresi HTTPS olmalı. HTTP yalnızca localhost için kullanılabilir.");
    }
    var path = url.pathname.replace(/\/+$/, "");
    return {
      baseUrl: url.origin + path,
      origin: url.origin,
      local: local,
    };
  }

  function parseAddresses(values) {
    var found = [];
    (values || []).forEach(function (value) {
      EMAIL_PATTERN.lastIndex = 0;
      var matches = String(value || "").match(EMAIL_PATTERN) || [];
      matches.forEach(function (address) {
        var normalized = address.toLowerCase();
        if (found.indexOf(normalized) < 0) {
          found.push(normalized);
        }
      });
    });
    return found;
  }

  function normalizeDomains(values) {
    return (values || []).map(function (value) {
      return String(value || "").trim().toLowerCase().replace(/^@/, "").replace(/\.$/, "");
    }).filter(Boolean);
  }

  function buildInspectPayload(draft, internalDomains) {
    var recipients = parseAddresses(draft.recipients || []);
    var domains = normalizeDomains(internalDomains);
    var content = String(draft.subject || "") + "\n" + String(draft.body || "");
    if (!content.trim()) {
      throw new Error("Taslakta taranacak konu veya ileti gövdesi yok.");
    }
    if (content.length > MAX_TEXT_CHARS) {
      throw new Error("İleti 200.000 karakter sınırını aşıyor; içerik kesilerek taranmayacak.");
    }
    var recipientExternal = !recipients.length || recipients.some(function (address) {
      var domain = address.split("@").pop();
      return domains.indexOf(domain) < 0;
    });
    return {
      content: content,
      channel: "email",
      sender: String(draft.sender || "gmail-user").slice(0, 256),
      sender_role: "general",
      recipient: (recipients.join(", ") || "unspecified").slice(0, 256),
      recipient_external: recipientExternal,
      early_stop: true,
      write_audit: true,
      mode: "enforce",
    };
  }

  function isSendAction(label) {
    var normalized = String(label || "")
      .normalize("NFKC")
      .replace(/[\u200E\u200F\u202A-\u202E\u2066-\u2069]/g, "")
      .replace(/\s*\([^)]*\)\s*$/, "")
      .trim()
      .toLowerCase()
      .replace(/\s+/g, " ");
    return /^(send|send & archive|schedule send|gönder|gönder ve arşivle|gönderimi zamanla)$/.test(normalized);
  }

  function isAllowed(result) {
    if (!result || result.mode === "monitor") {
      return false;
    }
    var decision = Object.prototype.hasOwnProperty.call(result, "enforced_decision")
      ? result.enforced_decision
      : result.decision;
    decision = String(decision || "").toLowerCase();
    return decision === "allow";
  }

  return {
    MAX_TEXT_CHARS: MAX_TEXT_CHARS,
    buildInspectPayload: buildInspectPayload,
    isAllowed: isAllowed,
    isLoopback: isLoopback,
    isSendAction: isSendAction,
    normalizeApiBase: normalizeApiBase,
    normalizeDomains: normalizeDomains,
    parseAddresses: parseAddresses,
  };
}));
