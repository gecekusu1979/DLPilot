"use strict";

importScripts("core.js");

var core = globalThis.DLPilotGmailCore;
var storageAccessReady = typeof chrome.storage.local.setAccessLevel === "function"
  ? chrome.storage.local.setAccessLevel({ accessLevel: "TRUSTED_CONTEXTS" })
  : Promise.resolve();

function isGmailSender(sender) {
  return Boolean(sender && typeof sender.url === "string" &&
    sender.url.indexOf("https://mail.google.com/") === 0);
}

async function loadConfig() {
  await storageAccessReady;
  var saved = await chrome.storage.local.get(["apiBaseUrl", "apiKey", "internalDomains"]);
  if (!saved.apiBaseUrl) {
    throw new Error("DLPilot API adresi ayarlanmamış. Uzantı ayarlarını açın.");
  }
  var normalized = core.normalizeApiBase(saved.apiBaseUrl);
  var apiKey = String(saved.apiKey || "").trim();
  if (!normalized.local && !apiKey) {
    throw new Error("Uzak DLPilot API için API anahtarı gerekli.");
  }
  var permission = await chrome.permissions.contains({
    origins: [normalized.origin + "/*"],
  });
  if (!permission) {
    throw new Error("API sunucusu için erişim izni yok. Uzantı ayarlarında adresi yeniden kaydedin.");
  }
  return {
    baseUrl: normalized.baseUrl,
    origin: normalized.origin,
    apiKey: apiKey,
    internalDomains: core.normalizeDomains(saved.internalDomains || []),
  };
}

async function apiRequest(path, method, body) {
  var config = await loadConfig();
  var controller = new AbortController();
  var timer = setTimeout(function () { controller.abort(); }, 12000);
  var headers = {};
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
  }
  if (config.apiKey) {
    headers["X-API-Key"] = config.apiKey;
  }
  try {
    var response = await fetch(config.baseUrl + path, {
      method: method,
      headers: headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      cache: "no-store",
      signal: controller.signal,
    });
    var responseText = await response.text();
    var data;
    try {
      data = responseText ? JSON.parse(responseText) : {};
    } catch (error) {
      throw new Error("DLPilot API geçerli JSON yanıtı vermedi.");
    }
    if (!response.ok) {
      throw new Error(data.detail || ("DLPilot API HTTP " + response.status));
    }
    return data;
  } catch (error) {
    if (controller.signal.aborted) {
      throw new Error("DLPilot API 12 saniye içinde yanıt vermedi.");
    }
    throw error;
  } finally {
    clearTimeout(timer);
  }
}

async function handleMessage(message, sender) {
  if (!message || typeof message.type !== "string") {
    throw new Error("Uzantı isteği geçersiz.");
  }
  if (message.type === "DLPILOT_STATUS") {
    var saved = await chrome.storage.local.get(["apiBaseUrl", "apiKey", "internalDomains"]);
    return {
      configured: Boolean(saved.apiBaseUrl),
      apiBaseUrl: saved.apiBaseUrl || "",
      hasApiKey: Boolean(saved.apiKey),
      internalDomainCount: Array.isArray(saved.internalDomains) ? saved.internalDomains.length : 0,
    };
  }
  if (message.type === "DLPILOT_HEALTH") {
    return await apiRequest("/health", "GET");
  }
  if (!isGmailSender(sender)) {
    throw new Error("Tarama isteği yalnızca Gmail web sayfasından kabul edilir.");
  }
  if (message.type === "DLPILOT_INSPECT") {
    var config = await loadConfig();
    var payload = core.buildInspectPayload(message.draft || {}, config.internalDomains);
    return await apiRequest("/v1/inspect", "POST", payload);
  }
  if (message.type === "DLPILOT_MASK") {
    var subject = String((message.draft || {}).subject || "");
    var body = String((message.draft || {}).body || "");
    if ((subject + "\n" + body).length > core.MAX_TEXT_CHARS) {
      throw new Error("İleti 200.000 karakter sınırını aşıyor; içerik kesilerek maskelenmeyecek.");
    }
    var masked = await Promise.all([
      subject ? apiRequest("/v1/mask", "POST", { content: subject, mode: "placeholder" }) : Promise.resolve({ masked_content: "" }),
      body ? apiRequest("/v1/mask", "POST", { content: body, mode: "placeholder" }) : Promise.resolve({ masked_content: "" }),
    ]);
    if (typeof masked[0].masked_content !== "string" || typeof masked[1].masked_content !== "string") {
      throw new Error("Maskeleme yanıtında önizleme bulunamadı.");
    }
    return { subject: masked[0].masked_content, body: masked[1].masked_content };
  }
  throw new Error("Uzantı isteği tanınmıyor.");
}

chrome.runtime.onMessage.addListener(function (message, sender, sendResponse) {
  handleMessage(message, sender).then(function (data) {
    sendResponse({ ok: true, data: data });
  }).catch(function (error) {
    sendResponse({
      ok: false,
      error: error && error.message ? error.message : "DLPilot isteği başarısız oldu.",
    });
  });
  return true;
});
