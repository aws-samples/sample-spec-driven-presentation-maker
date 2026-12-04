// sdpm MCP Apps bridge: JSON-RPC 2.0 over postMessage between a view and its host.
// No SDK and no network. Inlined into each view where the view's script asks for it.
(function () {
  "use strict";
  var nextId = 1;
  var pending = new Map();
  var toolResultHandlers = [];
  var lastToolResult = null;
  var toolInputHandlers = [];
  var lastHeight = 0;
  var lastWidth = 0;
  var bridge = { hostContext: {}, hostCapabilities: {}, toolInput: null };

  function send(msg) {
    // The host's sandbox has an opaque origin, so no target origin can be named; replies are
    // accepted only from window.parent (see the listener below).
    window.parent.postMessage(msg, "*");
  }

  bridge.request = function (method, params) {
    var id = nextId++;
    send({ jsonrpc: "2.0", id: id, method: method, params: params || {} });
    return new Promise(function (resolve, reject) {
      pending.set(id, { resolve: resolve, reject: reject });
    });
  };

  bridge.notify = function (method, params) {
    send({ jsonrpc: "2.0", method: method, params: params || {} });
  };

  // tools/call through the host; resolves with the CallToolResult (check isError).
  bridge.callTool = function (name, args) {
    return bridge.request("tools/call", { name: name, arguments: args || {} });
  };

  // Adds a user message to the conversation (starts the agent's next turn).
  bridge.sendMessage = function (text) {
    return bridge.request("ui/message", { role: "user", content: [{ type: "text", text: text }] });
  };

  bridge.canDisplay = function (mode) {
    var modes = bridge.hostContext.availableDisplayModes;
    return Array.isArray(modes) && modes.indexOf(mode) >= 0;
  };

  // Asks for a display mode the host offers; resolves with the mode now in effect.
  bridge.requestDisplayMode = function (mode) {
    if (!bridge.canDisplay(mode)) return Promise.resolve(bridge.hostContext.displayMode || "inline");
    return bridge.request("ui/request-display-mode", { mode: mode }).then(function (r) {
      var now = (r && r.mode) || mode;
      bridge.hostContext.displayMode = now;
      if (now !== "fullscreen") remeasure();
      return now;
    });
  };

  bridge.onToolResult = function (fn) {
    toolResultHandlers.push(fn);
    if (lastToolResult) fn(lastToolResult);
  };

  // The arguments the model called the tool with (ui/notifications/tool-input), replayed to late handlers.
  bridge.onToolInput = function (fn) {
    toolInputHandlers.push(fn);
    if (bridge.toolInput) fn(bridge.toolInput);
  };

  // The CONTENT's size, not the document's. ``documentElement.scrollHeight`` is the larger of
  // the content and the frame, so once the host has grown the frame for fullscreen it can
  // never read smaller: the height ratchets up, the equal-to-last guard then skips the shrink,
  // and the view stays as tall as the full screen after returning to inline. ``body`` has no
  // height of its own in either view, so its box is the content.
  bridge.reportSize = function () {
    // In fullscreen the host owns the frame. A size from here would fight it, and it is also
    // the size we must not remember for when we come back.
    if (bridge.hostContext.displayMode === "fullscreen") return;
    var box = document.body.getBoundingClientRect();
    var width = Math.ceil(Math.max(box.width, document.body.scrollWidth));
    var height = Math.ceil(Math.max(box.height, document.body.scrollHeight));
    if (width === lastWidth && height === lastHeight) return;
    lastWidth = width;
    lastHeight = height;
    bridge.notify("ui/notifications/size-changed", { width: width, height: height });
  };

  // Measure again having forgotten what fullscreen measured, so the size the host already has
  // is reported to it again even when the content never changed: that report is the only thing
  // that brings the frame back down.
  // Measured now, and again once the layout has settled. The settled pass cannot be an
  // animation frame alone: a frame the host keeps mounted but out of view is served no
  // animation frames, and the view would stay as tall as the full screen until something else
  // resized it. Both follow-ups return at once when nothing moved.
  function remeasure() {
    lastWidth = 0;
    lastHeight = 0;
    bridge.reportSize();
    requestAnimationFrame(function () {
      requestAnimationFrame(bridge.reportSize);
    });
    setTimeout(bridge.reportSize, 150);
  }

  // Only the host (the parent frame) talks to this view.
  window.addEventListener("message", function (ev) {
    if (ev.source !== window.parent) return;
    var m = ev.data;
    if (!m || m.jsonrpc !== "2.0") return;
    if (m.id != null && !m.method) {
      var p = pending.get(m.id);
      if (!p) return;
      pending.delete(m.id);
      if (m.error) p.reject(new Error(m.error.message || "error"));
      else p.resolve(m.result);
      return;
    }
    if (m.method === "ui/notifications/tool-result") {
      lastToolResult = m.params || {};
      toolResultHandlers.forEach(function (fn) { fn(lastToolResult); });
      return;
    }
    if (m.method === "ui/notifications/tool-input") {
      bridge.toolInput = m.params || {};
      toolInputHandlers.forEach(function (fn) { fn(bridge.toolInput); });
      return;
    }
    if (m.method === "ui/notifications/host-context-changed") {
      var wasFullscreen = bridge.hostContext.displayMode === "fullscreen";
      Object.assign(bridge.hostContext, m.params || {});
      // A host may put the view back inline without the view asking.
      if (wasFullscreen && bridge.hostContext.displayMode !== "fullscreen") remeasure();
      return;
    }
    if (m.id != null && m.method) send({ jsonrpc: "2.0", id: m.id, result: {} }); // ui/resource-teardown, ping
  });

  document.addEventListener("DOMContentLoaded", function () {
    new ResizeObserver(bridge.reportSize).observe(document.body);
  });

  bridge.ready = bridge.request("ui/initialize", {
    appInfo: { name: document.documentElement.dataset.app || "sdpm", version: "1" },
    appCapabilities: { availableDisplayModes: ["inline", "fullscreen"] },
    protocolVersion: "2026-01-26"
  }).then(function (r) {
    bridge.hostCapabilities = (r && r.hostCapabilities) || {};
    bridge.hostContext = (r && r.hostContext) || {};
    bridge.notify("ui/notifications/initialized", {});
    return r;
  });

  window.sdpmBridge = bridge;
})();
