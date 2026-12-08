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

function collectMessage() {
  var item = Office.context.mailbox.item;
  return Promise.all([
    getAsyncValue(function (cb) { item.body.getAsync(Office.CoercionType.Text, cb); }),
    getAsyncValue(function (cb) { item.to.getAsync(cb); }),
    getAsyncValue(function (cb) { item.cc.getAsync(cb); }),
    getAsyncValue(function (cb) { item.bcc.getAsync(cb); }),
    getAsyncValue(function (cb) { item.subject.getAsync(cb); }),
  ]).then(function (v) {
    var recipients = [].concat(v[1] || [], v[2] || [], v[3] || []).map(function (r) { return r.emailAddress; });
    return { body: v[0] || "", subject: v[4] || "", recipients: recipients };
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
  var item = Office.context.mailbox.item;
  collectMessage().then(function (msg) {
    var payload = msg.subject + "\n" + msg.body;
    var fingerprint = dlpHash(payload + "|" + msg.recipients.join(","));
    return getAsyncValue(function (cb) { item.sessionData.getAsync("dlpilotOverride", cb); })
      .catch(function () { return ""; })
      .then(function (override) {
        if (override && override === fingerprint) {
          event.completed({ allowEvent: true });  // kullanıcı bu ileti için gerekçe kaydetti
          return null;
        }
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
            event.completed({
              allowEvent: false,
              errorMessage: policyTip(res),
              cancelLabel: "DLPilot kararı",
              commandId: "dlpilotOpenPane",
            });
          } else {
            event.completed({ allowEvent: true });
          }
        });
      });
  }).catch(function (err) {
    event.completed({
      allowEvent: false,
      errorMessage: "DLPilot denetimi yapılamadı (" + (err && err.message ? err.message : "bağlantı") +
        "). İletiyi göndermeden önce hassas veri içermediğinden emin olun.",
    });
  });
}

Office.actions.associate("onMessageSendHandler", onMessageSendHandler);
