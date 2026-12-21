// Property inspector for Pulsar Mouse Controller.
// Binds every <select data-setting="name" data-default="value"> to the action's settings:
// a change is saved at once (setSettings), and the plugin redraws the key or knob.
// The "device" select is filled from the plugin: sendToPlugin {"request": "listDevices"} is answered with
// sendToPropertyInspector {"devices": [{"id", "name", "aliases"}]}.
"use strict";

let socket = null;
let piUUID = null;
let actionUUID = null;
let settings = {};
let devices = null; // null until the plugin answered

function option(select, value, text) {
  const o = document.createElement("option");
  o.value = value;
  o.textContent = text;
  select.appendChild(o);
}

function fillDevices() {
  const select = document.querySelector("select[data-setting='device']");
  if (!select) return;
  const saved = settings.device || "";
  const known = devices || [];
  select.textContent = "";
  option(select, "", "First device found");
  known.forEach((d) => option(select, d.id, d.name));
  const merged = known.find((d) => (d.aliases || []).includes(saved));
  if (merged) {
    select.dataset.shown = merged.id; // the saved id is another name of a listed device
  } else {
    delete select.dataset.shown;
    if (saved && !known.some((d) => d.id === saved)) {
      option(select, saved, devices === null ? "Saved device" : "Saved device (not connected)");
    }
  }
}

function fill() {
  fillDevices();
  document.querySelectorAll("[data-setting]").forEach((el) => {
    const value = settings[el.dataset.setting];
    el.value = el.dataset.shown || (value === undefined || value === "" ? el.dataset.default : value);
  });
}

function send(message) {
  if (socket && socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify(message));
}

function save(el) {
  settings[el.dataset.setting] = el.value;
  send({ event: "setSettings", context: piUUID, payload: settings });
}

function requestDevices() {
  send({ event: "sendToPlugin", action: actionUUID, context: piUUID, payload: { request: "listDevices" } });
}

// Stream Dock calls this when the property inspector opens.
// eslint-disable-next-line no-unused-vars
function connectElgatoStreamDeckSocket(port, uuid, registerEvent, appInfo, actionInfo) {
  piUUID = uuid;
  try {
    const info = JSON.parse(actionInfo);
    actionUUID = info.action;
    settings = info.payload.settings || {};
  } catch (e) {
    settings = {};
  }
  fill();
  socket = new WebSocket("ws://127.0.0.1:" + port);
  socket.onopen = () => {
    send({ event: registerEvent, uuid: uuid });
    send({ event: "getSettings", context: uuid });
    requestDevices();
  };
  socket.onmessage = (message) => {
    const data = JSON.parse(message.data);
    if (data.event === "didReceiveSettings") {
      settings = (data.payload && data.payload.settings) || {};
      fill();
    } else if (data.event === "sendToPropertyInspector" && data.payload && Array.isArray(data.payload.devices)) {
      devices = data.payload.devices;
      fill();
    }
  };
}

document.addEventListener("change", (event) => {
  if (event.target.dataset && event.target.dataset.setting) save(event.target);
});

document.addEventListener("click", (event) => {
  if (event.target.id === "rescan") requestDevices();
});
