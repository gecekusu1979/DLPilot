"use strict";

(function () {
  var core = globalThis.DLPilotGmailCore;
  var approved = new WeakMap();
  var inFlight = new WeakSet();
  var ui = null;
  var lastComposer = null;
  var lastDraft = null;

  function createElement(tag, className, text) {
    var element = document.createElement(tag);
    if (className) {
      element.className = className;
    }
    if (text !== undefined) {
      element.textContent = text;
    }
    return element;
  }

  function createButton(text, className, handler) {
    var button = createElement("button", className, text);
    button.type = "button";
    button.addEventListener("click", handler);
    return button;
  }

  function createUi() {
    if (ui) {
      return ui;
    }
    var host = document.createElement("div");
    host.id = "dlpilot-gmail-guard";
    host.style.cssText = "position:fixed;right:16px;bottom:16px;z-index:2147483647;";
    var shadow = host.attachShadow({ mode: "open" });
    var stylesheet = document.createElement("link");
    stylesheet.rel = "stylesheet";
    stylesheet.href = chrome.runtime.getURL("styles.css");
    shadow.appendChild(stylesheet);

    var panel = createElement("section", "panel");
    panel.setAttribute("aria-label", "DLPilot Gmail denetimi");
    var header = createElement("header", "header");
    var title = createElement("strong", "", "DLPilot");
    var minimize = createButton("Gizle", "quiet", function () {
      panel.hidden = true;
      badge.hidden = false;
      badge.focus();
    });
    header.appendChild(title);
    header.appendChild(minimize);

    var status = createElement("p", "status", "Gmail gönderileri DLPilot ile denetleniyor.");
    status.setAttribute("role", "status");
    status.setAttribute("aria-live", "polite");
    var details = createElement("p", "details", "Denetim tamamlanmadan gönderim devam etmez.");
    var maskButton = createButton("Maskeli önizleme", "secondary", function () {
      if (lastComposer && lastDraft) {
        showMaskedPreview(lastComposer, lastDraft);
      }
    });
    maskButton.hidden = true;

    var preview = createElement("div", "preview");
    preview.hidden = true;
    var previewTitle = createElement("strong", "", "Maskeli önizleme");
    var previewNote = createElement("p", "details", "Metni kontrol edip kopyalayın; Gmail taslağı otomatik değiştirilmez.");
    var subjectLabel = createElement("label", "", "Konu");
    var subject = createElement("textarea", "preview-field");
    subject.rows = 2;
    subject.readOnly = true;
    var bodyLabel = createElement("label", "", "Gövde");
    var body = createElement("textarea", "preview-field");
    body.rows = 6;
    body.readOnly = true;
    var copySubject = createButton("Konuyu kopyala", "secondary", function () {
      copyText(subject, "Konu panoya kopyalandı; Gmail'deki konu alanına yapıştırın.");
    });
    var copyBody = createButton("Gövdeyi kopyala", "secondary", function () {
      copyText(body, "Gövde panoya kopyalandı; Gmail'deki ileti alanına yapıştırın.");
    });
    var closePreview = createButton("Önizlemeyi kapat", "quiet", function () {
      preview.hidden = true;
    });
    preview.appendChild(previewTitle);
    preview.appendChild(previewNote);
    preview.appendChild(subjectLabel);
    preview.appendChild(subject);
    preview.appendChild(bodyLabel);
    preview.appendChild(body);
    preview.appendChild(copySubject);
    preview.appendChild(copyBody);
    preview.appendChild(closePreview);

    var badge = createButton("DLPilot", "badge", function () {
      badge.hidden = true;
      panel.hidden = false;
      minimize.focus();
    });
    badge.hidden = true;
    panel.appendChild(header);
    panel.appendChild(status);
    panel.appendChild(details);
    panel.appendChild(maskButton);
    panel.appendChild(preview);
    shadow.appendChild(panel);
    shadow.appendChild(badge);
    document.documentElement.appendChild(host);
    ui = {
      panel: panel,
      badge: badge,
      status: status,
      details: details,
      maskButton: maskButton,
      preview: preview,
      previewSubject: subject,
      previewBody: body,
    };
    return ui;
  }

  function setStatus(message, state, canMask) {
    var surface = createUi();
    surface.panel.hidden = false;
    surface.badge.hidden = true;
    surface.status.textContent = message;
    surface.status.className = "status" + (state ? " " + state : "");
    surface.maskButton.hidden = !canMask;
  }

  function sendMessage(message) {
    return chrome.runtime.sendMessage(message).then(function (response) {
      if (!response || !response.ok) {
        throw new Error(response && response.error ? response.error : "DLPilot API isteği başarısız oldu.");
      }
      return response.data;
    });
  }

  function findComposeRoot(element) {
    var current = element instanceof Element ? element : null;
    while (current && current !== document.body && current !== document.documentElement) {
      if (current.querySelector &&
          current.querySelector('input[name="subjectbox"]') &&
          current.querySelector('[contenteditable="true"]')) {
        return current;
      }
      current = current.parentElement;
    }
    return null;
  }

  function readDraft(composer) {
    var subjectField = composer.querySelector('input[name="subjectbox"]');
    var bodyField = composer.querySelector('[contenteditable="true"]');
    if (!subjectField || !bodyField) {
      throw new Error("Gmail taslağının konu veya gövde alanı okunamadı.");
    }
    var recipientFields = composer.querySelectorAll(
      'input[name="to"], input[name="cc"], input[name="bcc"], [email], [data-hovercard-id]'
    );
    var recipientValues = [];
    Array.prototype.forEach.call(recipientFields, function (field) {
      recipientValues.push(field.value || "");
      recipientValues.push(field.getAttribute("email") || "");
      recipientValues.push(field.getAttribute("data-hovercard-id") || "");
      recipientValues.push(field.innerText || field.textContent || "");
    });
    var recipientAddresses = core.parseAddresses(recipientValues);
    var recipientAreas = composer.querySelectorAll('[name="to"], [name="cc"], [name="bcc"]');
    var recipientText = [];
    Array.prototype.forEach.call(recipientAreas, function (field) {
      recipientText.push(field.value || field.innerText || field.textContent || "");
    });
    return {
      subject: subjectField.value || "",
      body: bodyField.innerText || bodyField.textContent || "",
      recipients: recipientAddresses,
      recipientText: recipientText.join(" | "),
      sender: "gmail-user",
    };
  }

  function draftIdentity(draft) {
    return JSON.stringify([
      draft.subject,
      draft.body,
      draft.recipients,
      draft.recipientText,
    ]);
  }

  function findSendButton(target) {
    var current = target instanceof Element ? target : null;
    while (current && current !== document.documentElement) {
      if (current.matches && current.matches('button, [role="button"], [data-tooltip]')) {
        var labels = [
          current.getAttribute("aria-label"),
          current.getAttribute("data-tooltip"),
          current.getAttribute("title"),
          current.innerText,
          current.textContent,
        ];
        if (labels.some(core.isSendAction)) {
          return current;
        }
      }
      current = current.parentElement;
    }
    return null;
  }

  function findSendButtonIn(composer) {
    var candidates = composer.querySelectorAll('button, [role="button"], [data-tooltip]');
    for (var index = 0; index < candidates.length; index += 1) {
      var button = candidates[index];
      var labels = [
        button.getAttribute("aria-label"),
        button.getAttribute("data-tooltip"),
        button.getAttribute("title"),
        button.innerText,
        button.textContent,
      ];
      if (labels.some(core.isSendAction)) {
        return button;
      }
    }
    return null;
  }

  function currentIdentity(composer) {
    try {
      return draftIdentity(readDraft(composer));
    } catch (error) {
      return null;
    }
  }

  function onSendClick(event) {
    var button = findSendButton(event.target);
    if (!button) {
      return;
    }
    var composer = findComposeRoot(button);
    if (!composer) {
      event.preventDefault();
      event.stopImmediatePropagation();
      setStatus("Gönderim durduruldu: Gmail taslağı güvenli biçimde okunamadı.", "error", false);
      return;
    }
    var current = currentIdentity(composer);
    var approval = approved.get(composer);
    if (approval && approval.expiresAt > Date.now() && approval.identity === current) {
      approved.delete(composer);
      return;
    }
    if (approval) {
      approved.delete(composer);
    }
    event.preventDefault();
    event.stopImmediatePropagation();
    reviewBeforeSend(composer);
  }

  function onSendShortcut(event) {
    if (event.key !== "Enter" || (!event.ctrlKey && !event.metaKey)) {
      return;
    }
    var composer = findComposeRoot(document.activeElement);
    if (!composer) {
      return;
    }
    var approval = approved.get(composer);
    if (approval && approval.expiresAt > Date.now() &&
        approval.identity === currentIdentity(composer)) {
      setTimeout(function () {
        var current = approved.get(composer);
        if (current === approval) {
          approved.delete(composer);
        }
      }, 1000);
      return;
    }
    event.preventDefault();
    event.stopImmediatePropagation();
    reviewBeforeSend(composer);
  }

  function reviewBeforeSend(composer) {
    if (inFlight.has(composer)) {
      setStatus("Denetim sürüyor; gönderim bekletiliyor.", "warning", false);
      return;
    }
    var draft;
    var identity;
    try {
      draft = readDraft(composer);
      identity = draftIdentity(draft);
      core.buildInspectPayload(draft, []);
    } catch (error) {
      setStatus("Gönderim durduruldu: " + error.message, "error", false);
      return;
    }
    inFlight.add(composer);
    lastComposer = composer;
    lastDraft = draft;
    setStatus("Taslak ve alıcılar DLPilot ile denetleniyor…", "warning", false);
    sendMessage({ type: "DLPILOT_INSPECT", draft: draft }).then(function (result) {
      if (currentIdentity(composer) !== identity) {
        approved.delete(composer);
        setStatus("Taslak denetim sırasında değişti. Son hâli yeniden denetlemek için tekrar gönderin.", "warning", false);
        return;
      }
      if (core.isAllowed(result)) {
        approved.set(composer, {
          identity: identity,
          expiresAt: Date.now() + 15000,
        });
        setStatus("DLPilot izin verdi. Göndermek için 15 saniye içinde Gönder'e tekrar tıklayın.", "success", false);
      } else {
        approved.delete(composer);
        var decision = result.enforced_decision || result.decision || "karar yok";
        var rationale = result.rationale_tr || result.rationale || "Gerekçe API yanıtında yok.";
        setStatus("Gönderim durduruldu (" + decision + "). " + rationale, "error", true);
      }
    }).catch(function (error) {
      approved.delete(composer);
      setStatus("Gönderim durduruldu; DLPilot denetimi başarısız: " + error.message, "error", false);
    }).then(function () {
      inFlight.delete(composer);
    });
  }

  function showMaskedPreview(composer, draft) {
    var identity = draftIdentity(draft);
    setStatus("Maskeli önizleme hazırlanıyor…", "warning", false);
    sendMessage({ type: "DLPILOT_MASK", draft: draft }).then(function (result) {
      if (currentIdentity(composer) !== identity) {
        throw new Error("Taslak değişti; önizleme güncel değil.");
      }
      var surface = createUi();
      surface.previewSubject.value = result.subject;
      surface.previewBody.value = result.body;
      surface.preview.hidden = false;
      setStatus("Önizlemeyi kontrol edin. Gmail taslağı değiştirilmedi.", "success", true);
    }).catch(function (error) {
      setStatus("Maskeli önizleme oluşturulamadı: " + error.message, "error", true);
    });
  }

  function copyText(field, message) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(field.value).then(function () {
        setStatus(message, "success", true);
      }).catch(function () {
        field.focus();
        field.select();
        setStatus("Metin seçildi; Ctrl+C ile kopyalayın.", "warning", true);
      });
      return;
    }
    field.focus();
    field.select();
    setStatus("Metin seçildi; Ctrl+C ile kopyalayın.", "warning", true);
  }

  createUi();
  document.addEventListener("click", onSendClick, true);
  document.addEventListener("keydown", onSendShortcut, true);
  sendMessage({ type: "DLPILOT_STATUS" }).then(function (status) {
    if (!status.configured) {
      setStatus("DLPilot API ayarlanmamış. Gönderim koruma amacıyla durdurulur; uzantı ayarlarını açın.", "warning", false);
    }
  }).catch(function () {
    setStatus("DLPilot uzantı servisine erişilemiyor. Gönderim koruma amacıyla durdurulur.", "error", false);
  });
}());
