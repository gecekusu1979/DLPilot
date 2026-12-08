"use strict";

var statusField = document.getElementById("status");
chrome.runtime.sendMessage({ type: "DLPILOT_STATUS" }).then(function (response) {
  if (!response || !response.ok) {
    statusField.textContent = "Uzantı durumu okunamadı.";
    return;
  }
  statusField.textContent = response.data.configured
    ? "API ayarlı. Gmail web taslakları gönderimden önce denetlenir."
    : "API ayarlı değil. Gmail gönderimleri koruma amacıyla durdurulur.";
}).catch(function () {
  statusField.textContent = "Uzantı servisine erişilemiyor.";
});

document.getElementById("openSettings").addEventListener("click", function () {
  chrome.runtime.openOptionsPage();
});
