/*
 * DLPilot Outlook eklentisi: OnMessageSend (Smart Alerts) olay işleyicisi.
 * DENENMEDİ: gerçek Outlook'ta çalıştırılmadı; README'deki sideload adımlarına bakın.
 *
 * Gövde + alıcılar DLPilot /v1/inspect'e gider. block / quarantine / escalate
 * kararında gönderim durdurulur ve Türkçe politika ipucu gösterilir; "DLPilot
 * kararı" görev bölmesi gerekçeyle geçersiz kılma (/v1/events/{id}/override)
 * ve yanlış pozitif bildirimi (/v1/events/{id}/false-positive) sunar.
 * DLPilot'a ulaşılamazsa gönderim engellenmez ama kullanıcı uyarılır
 * (SoftBlock: Outlook yine de "gönder" seçeneği gösterir).
 */
/* global Office */

// API adresi: DLPilot sunucusu bu kaynağa CORS izni vermeli (DLPILOT_CORS_ORIGINS).
var DLPILOT_API = "https://localhost:8000";
// Not: API anahtarını istemci koduna gömmeyin; anahtar gerekiyorsa bir ters vekil (reverse proxy) ekler.
var INTERNAL_DOMAINS = ["kurum.local", "dlpilot.example"];
var STOPPING = { block: true, quarantine: true, escalate: true };

function dlpHash(text) {  // djb2: aynı ileti mi? (geçersiz kılma sonrası tekrar gönderim için)
  var h = 5381;
  for (var i = 0; i < text.length; i++) { h = ((h << 5) + h + text.charCodeAt(i)) | 0; }
  return String(h >>> 0);
}

function getAsyncValue(fn) {
  return new Promise(function (resolve, reject) {
    fn(function (result) {
      if (result.status === Office.AsyncResultStatus.Succeeded) { resolve(result.value); }
      else { reject(result.error); }
    });
  });
}

function traceStage(id, stage) {
  if (typeof fetch !== "function") {
    console.warn("DLPilot tanılama isteği bu çalışma zamanında desteklenmiyor.");
    return;
  }
  fetch(DLPILOT_API + "/health?outlook_diag=" + encodeURIComponent(id + ":" + stage), {
    cache: "no-store",
  }).catch(function (err) {
    console.error("DLPilot tanılama kaydı gönderilemedi", err);
  });
}

function collectMessage(item, event, setStage) {
  var message = { body: "", subject: "", recipients: [] };
  setStage("ileti gövdesi okunurken");
  return getAsyncValue(function (cb) {
    item.body.getAsync(Office.CoercionType.Text, { asyncContext: event }, cb);
  })
    .then(function (body) {
      message.body = body || "";
      setStage("Kime alanı okunurken");
      return getAsyncValue(function (cb) { item.to.getAsync({ asyncContext: event }, cb); });
    }).then(function (to) {
      message.recipients = message.recipients.concat(to || []);
      setStage("Bilgi alanı okunurken");
      return getAsyncValue(function (cb) { item.cc.getAsync({ asyncContext: event }, cb); });
    }).then(function (cc) {
      message.recipients = message.recipients.concat(cc || []);
      setStage("Gizli bilgi alanı okunurken");
      return getAsyncValue(function (cb) { item.bcc.getAsync({ asyncContext: event }, cb); });
    }).then(function (bcc) {
      message.recipients = message.recipients.concat(bcc || []);
      setStage("Konu alanı okunurken");
      return getAsyncValue(function (cb) { item.subject.getAsync({ asyncContext: event }, cb); });
    }).then(function (subject) {
      message.subject = subject || "";
      message.recipients = message.recipients.map(function (r) { return r.emailAddress; });
      return message;
    });
}

function isExternal(recipients) {
  return recipients.some(function (address) {
    var domain = String(address).split("@").pop().toLowerCase();
    return INTERNAL_DOMAINS.indexOf(domain) < 0;
  });
}

function policyTip(res) {
  var cites = (res.citations || []).map(function (c) { return c.chunk_id; }).join(", ");
  var label = { block: "engellendi", quarantine: "karantinaya alındı", escalate: "incelemeye gönderildi" }[res.decision];
  var text = "DLPilot: ileti " + label + ". " + (res.rationale_tr || res.rationale || "");
  if (cites) { text += " Dayanak: " + cites + "."; }
  text += " Hassas değerleri çıkarıp yeniden gönderin ya da 'DLPilot kararı' bölmesinden gerekçe yazın.";
  return text.slice(0, 500);
}

function onMessageSendHandler(event) {
  var traceId = String(Date.now());
  var completed = false;
  var stage = "Outlook ileti nesnesi okunurken";
  var watchdog = setTimeout(function () {
    complete({
      allowEvent: false,
      errorMessage: "DLPilot denetimi zaman aşımına uğradı (" + stage + "). Lütfen daha sonra yeniden deneyin.",
    });
  }, 4000);
  function complete(options) {
    if (completed) { return; }
    completed = true;
    clearTimeout(watchdog);
    traceStage(traceId, "event-completed");
    event.completed(options);
  }

  traceStage(traceId, "handler-start");
  var item;
  try {
    item = Office.context.mailbox.item;
  } catch (err) {
    complete({
      allowEvent: false,
      errorMessage: "Outlook ileti nesnesine erişilemedi: " +
        (err && err.message ? err.message : "Office.js hazır değil."),
    });
    return;
  }
  if (!item) {
    complete({
      allowEvent: false,
      errorMessage: "Outlook ileti nesnesi henüz hazır değil. Lütfen iletiyi yeniden açın.",
    });
    return;
  }

  stage = "Outlook ileti alanları okunurken";
  collectMessage(item, event, function (nextStage) {
    stage = nextStage;
    traceStage(traceId, nextStage);
  }).then(function (msg) {
    stage = "Outlook oturum bilgisi okunurken";
    traceStage(traceId, stage);
    var payload = msg.subject + "\n" + msg.body;
    var fingerprint = dlpHash(payload + "|" + msg.recipients.join(","));
    return getAsyncValue(function (cb) { item.sessionData.getAsync("dlpilotOverride", cb); })
      .catch(function () { return ""; })
      .then(function (override) {
        if (completed) { return null; }
        if (override && override === fingerprint) {
          complete({ allowEvent: true });  // kullanıcı bu ileti için gerekçe kaydetti
          return null;
        }
        stage = "DLPilot API yanıtı beklenirken";
        traceStage(traceId, stage);
        return fetch(DLPILOT_API + "/v1/inspect", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            content: payload.slice(0, 200000),
            channel: "email",
            sender: (Office.context.mailbox.userProfile || {}).emailAddress || "outlook-user",
            recipient: msg.recipients.join(", ").slice(0, 256) || "unspecified",
            recipient_external: isExternal(msg.recipients),
          }),
        }).then(function (r) {
          if (!r.ok) { throw new Error("HTTP " + r.status); }
          return r.json();
        }).then(function (res) {
          item.sessionData.setAsync("dlpilotEvent", JSON.stringify({
            event_id: res.event_id, decision: res.decision, rationale_tr: res.rationale_tr,
            fingerprint: fingerprint, actions: res.user_actions || {},
          }), function () {});
          if (STOPPING[res.decision]) {
            complete({
              allowEvent: false,
              errorMessage: policyTip(res),
              cancelLabel: "DLPilot kararı",
              commandId: "dlpilotOpenPane",
            });
          } else {
            complete({ allowEvent: true });
          }
        });
      });
  }).catch(function (err) {
    complete({
      allowEvent: false,
      errorMessage: "DLPilot denetimi yapılamadı (" + (err && err.message ? err.message : "bağlantı") +
        "). İletiyi göndermeden önce hassas veri içermediğinden emin olun.",
    });
  });
}

function registerOnMessageSendHandler(traceId) {
  if (typeof Office === "undefined" || !Office.actions ||
      typeof Office.actions.associate !== "function") {
    traceStage(traceId, "office-actions-unavailable");
    return;
  }
  try {
    traceStage(traceId, "registering-handler");
    Office.actions.associate("onMessageSendHandler", onMessageSendHandler);
    traceStage(traceId, "handler-registered");
  } catch (err) {
    traceStage(traceId, "handler-registration-failed");
    console.error("DLPilot OnMessageSend işleyicisi kaydedilemedi", err);
  }
}

var startupTraceId = String(Date.now());
traceStage(startupTraceId, "runtime-script-executed");
if (typeof Office === "undefined") {
  traceStage(startupTraceId, "office-api-unavailable");
} else if (Office.actions && typeof Office.actions.associate === "function") {
  registerOnMessageSendHandler(startupTraceId);
} else if (typeof Office.onReady === "function") {
  traceStage(startupTraceId, "waiting-for-office-ready");
  Office.onReady(function () { registerOnMessageSendHandler(startupTraceId); });
} else {
  traceStage(startupTraceId, "office-actions-unavailable");
}
