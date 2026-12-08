"use strict";

var apiBaseUrlField = document.getElementById("apiBaseUrl");
var apiKeyField = document.getElementById("apiKey");
var internalDomainsField = document.getElementById("internalDomains");
var saveButton = document.getElementById("saveButton");
var clearButton = document.getElementById("clearButton");
var statusField = document.getElementById("status");

function setStatus(message, state) {
  statusField.textContent = message;
  statusField.className = "status" + (state ? " " + state : "");
}

function loadSavedSettings() {
  chrome.storage.local.get(["apiBaseUrl", "apiKey", "internalDomains"]).then(function (saved) {
    apiBaseUrlField.value = saved.apiBaseUrl || "";
    apiKeyField.value = saved.apiKey || "";
    internalDomainsField.value = Array.isArray(saved.internalDomains)
      ? saved.internalDomains.join("\n")
      : "";
  }).catch(function (error) {
    setStatus("Ayarlar okunamadı: " + error.message, "error");
  });
}

async function saveSettings(event) {
  event.preventDefault();
  saveButton.disabled = true;
  setStatus("Ayarlar doğrulanıyor…", "warning");
  try {
    var normalized = DLPilotGmailCore.normalizeApiBase(apiBaseUrlField.value);
    var apiKey = apiKeyField.value.trim();
    if (!normalized.local && !apiKey) {
      throw new Error("Uzak DLPilot API için API anahtarı gerekli.");
    }
    var originPattern = normalized.origin + "/*";
    var granted = await chrome.permissions.request({ origins: [originPattern] });
    if (!granted) {
      throw new Error("DLPilot API sunucusu için Chrome erişim izni verilmedi.");
    }
    var internalDomains = DLPilotGmailCore.normalizeDomains(
      internalDomainsField.value.split(/\r?\n/)
    );
    await chrome.storage.local.set({
      apiBaseUrl: normalized.baseUrl,
      apiKey: apiKey,
      internalDomains: internalDomains,
    });
    var health;
    try {
      health = await chrome.runtime.sendMessage({ type: "DLPILOT_HEALTH" });
    } catch (error) {
      setStatus("Ayarlar kaydedildi; API bağlantı denetimi başarısız: " + error.message, "error");
      return;
    }
    if (!health || !health.ok) {
      setStatus(
        "Ayarlar kaydedildi; API bağlantı denetimi başarısız: " +
          (health && health.error ? health.error : "yanıt alınamadı."),
        "error"
      );
      return;
    }
    setStatus(
      "Ayarlar kaydedildi. DLPilot API erişilebilir." +
        (health.data.auth_required && !apiKey ? " API anahtarı tanımlı değil." : ""),
      health.data.auth_required && !apiKey ? "warning" : "success"
    );
  } catch (error) {
    setStatus(error && error.message ? error.message : "Ayarlar kaydedilemedi.", "error");
  } finally {
    saveButton.disabled = false;
  }
}

async function clearSettings() {
  clearButton.disabled = true;
  try {
    await chrome.storage.local.remove(["apiBaseUrl", "apiKey", "internalDomains"]);
    apiBaseUrlField.value = "";
    apiKeyField.value = "";
    internalDomainsField.value = "";
    setStatus("DLPilot bağlantı ayarları temizlendi.", "success");
  } catch (error) {
    setStatus("Ayarlar temizlenemedi: " + error.message, "error");
  } finally {
    clearButton.disabled = false;
  }
}

document.getElementById("settingsForm").addEventListener("submit", saveSettings);
clearButton.addEventListener("click", clearSettings);
loadSavedSettings();
