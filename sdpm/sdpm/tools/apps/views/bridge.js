// sdpm MCP Apps bridge: JSON-RPC 2.0 over postMessage between a view and its host.
// No SDK and no network. Inlined into each view where the view's script asks for it.
(function () {
  "use strict";
  var nextId = 1;
  var pending = new Map();
  var toolResultHandlers = [];
  var lastToolResult = null;
  var toolInputHandlers = [];
  var hostContextHandlers = [];
  var lastHeight = 0;
  var lastWidth = 0;
  var bridge = { hostContext: {}, hostCapabilities: {}, toolInput: null };

  // A host style variable: the spec's McpUiStyleVariableKey set, which are CSS custom
  // property names. Values may be any CSS colour form — Kiro Crew sends
  // --color-background-info as a color-mix() expression — so only the characters that could
  // end the declaration are refused.
  var VAR_NAME = /^--[A-Za-z0-9-]+$/;
  var VAR_VALUE = /^[^;{}<>]{1,200}$/;
  // The palette the view paints in: "default" is the host's, "dark" and "light" are the
  // view's own. A view that offers the choice calls setTheme; it lasts as long as this mount,
  // because a view frame has no origin and therefore no storage to remember it in.
  var themeChoice = "default";
  var hostVars = [];

  // Paint in the host's palette. The views declare a fallback for every variable they read
  // (:root{--bg:var(--color-background-primary,light-dark(…))}), so without this the fallback
  // is all they ever get and the view keeps the Web UI's palette inside any host.
  function applyHostStyles() {
    var root = document.documentElement;
    if (themeChoice !== "default") {
      // The host's colours belong to the host's theme; under a chosen one they would fight
      // it, so the view falls back to its own palette for the scheme now in force. The host
      // page around the view does not follow the choice, so the view paints its own ground
      // (base.css reads data-theme-choice).
      hostVars.forEach(function (name) { root.style.removeProperty(name); });
      hostVars = [];
      root.style.colorScheme = themeChoice;
      root.dataset.themeChoice = themeChoice;
      return;
    }
    delete root.dataset.themeChoice;
    var styles = bridge.hostContext.styles;
    var variables = styles && styles.variables;
    if (variables && typeof variables === "object") {
      Object.keys(variables).forEach(function (key) {
        var name = key.indexOf("--") === 0 ? key : "--" + key;
        var value = variables[key];
        if (VAR_NAME.test(name) && typeof value === "string" && VAR_VALUE.test(value)) {
          root.style.setProperty(name, value);
          if (hostVars.indexOf(name) < 0) hostVars.push(name);
        }
      });
    }
    var theme = bridge.hostContext.theme;
    // A host that sends no theme leaves the scheme to the OS (the stylesheet's own default).
    if (theme === "light" || theme === "dark") root.style.colorScheme = theme;
    else root.style.removeProperty("color-scheme");
    applySafeArea(root);
  }

  // The insets a host keeps clear of its own chrome (a phone's notch, a floating composer).
  // The views add them to their outer padding, so nothing lands under it.
  function applySafeArea(root) {
    var insets = bridge.hostContext.safeAreaInsets || {};
    ["top", "right", "bottom", "left"].forEach(function (side) {
      var value = insets[side];
      if (typeof value === "number" && isFinite(value) && value >= 0 && value <= 200) {
        root.style.setProperty("--safe-" + side, value + "px");
      } else {
        root.style.removeProperty("--safe-" + side);
      }
    });
  }

  // The reader's choice of palette: "default" follows the host, "dark" and "light" ignore
  // it. Anything else reads as "default". Returns the choice now in force.
  bridge.setTheme = function (choice) {
    themeChoice = choice === "dark" || choice === "light" ? choice : "default";
    applyHostStyles();
    return themeChoice;
  };

  bridge.theme = function () { return themeChoice; };

  // The language the views write in: "default" takes the reader's, "en" and "ja" are chosen.
  // Like the theme, it lasts as long as this mount, because a view frame has no origin and
  // therefore no storage to remember it in.
  var languageChoice = "default";

  // Whose language "default" is: the host's if it sends one (the MCP Apps host context's
  // locale), and otherwise the browser's, which is the reader's own setting.
  function readerLanguage() {
    var tags = [bridge.hostContext.locale, typeof navigator === "undefined" ? null : navigator.language];
    for (var i = 0; i < tags.length; i++) {
      if (typeof tags[i] === "string" && /^ja\b/i.test(tags[i])) return "ja";
      if (typeof tags[i] === "string" && tags[i]) return "en";
    }
    return "en";
  }

  // The reader's choice of language. Anything but "ja" or "en" reads as "default". Returns
  // the language now in force, which is what a view writes in.
  bridge.setLanguage = function (choice) {
    languageChoice = choice === "ja" || choice === "en" ? choice : "default";
    return bridge.language();
  };

  bridge.language = function () {
    return languageChoice === "default" ? readerLanguage() : languageChoice;
  };

  bridge.languageChoice = function () { return languageChoice; };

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
      // A host that answers the request need not also announce the change, so the fold is
      // told here as well as on host-context-changed.
      if (syncFold) syncFold();
      frameChanged();
      if (now !== "fullscreen") remeasure();
      return now;
    });
  };

  // --- folding a view away -----------------------------------------------------------------
  // A view sits in the conversation at the height of its content — a slide's worth, for the
  // deck viewer — and stays there for as long as the conversation does, one for every tool
  // call that drew one. MCP Apps has display modes for more room (fullscreen, pip) and none
  // for less, and a host need not offer a way to put a view away — some offer only controls
  // that make the frame larger. What a host that sizes the frame from
  // ui/notifications/size-changed does honour is a smaller size, so a folded view hides
  // everything but its header, and the size reported for it is the height of that. On a host
  // with a fixed or grow-only frame nothing breaks: folding leaves the space under the header
  // empty instead of giving it back.
  //
  // ``root`` takes data-folded, which the view's stylesheet reads. ``button`` toggles it and
  // carries aria-expanded. ``say(folded)`` puts the view's own words and icon on the button.
  // In full screen the host owns the frame's height, so there is nothing to fold into: the
  // button goes, and a view that was folded when the host took it full screen opens.
  var syncFold = null;
  bridge.foldable = function (root, button, say) {
    function folded() { return root.dataset.folded === "true"; }
    // Nothing is reported from here: the body's own size changes when what is under the
    // header goes or comes back, and the observer at the foot of this file reports that.
    function apply(on) {
      var full = bridge.hostContext.displayMode === "fullscreen";
      on = !!on && !full;
      root.dataset.folded = on ? "true" : "false";
      button.hidden = full;
      button.setAttribute("aria-expanded", on ? "false" : "true");
      say(on);
    }
    syncFold = function () { apply(folded()); };
    button.onclick = function () { apply(!folded()); };
    bridge.onHostContext(syncFold);
    apply(false);
    // set(on) folds or opens; folded() reads it; refresh() says the words again, for a view
    // whose language changed.
    return { set: apply, folded: folded, refresh: syncFold };
  };

  // --- full screen ---------------------------------------------------------------------------
  // The one place a view asks the host for a display mode: nothing a reader does inside a
  // view changes the host's layout except pressing this. ``root`` takes data-full, which the
  // view's stylesheet reads to size itself against the frame, since in full screen the host
  // owns the frame's height. ``say(full)`` puts the view's own words and icon on the button.
  // The button is only there on a host that offers the mode.
  //
  // The host may also end full screen itself, with Esc or its own control, and says so in the
  // host context instead of in an answer to anything the view asked. Without following that,
  // the button kept offering to exit a mode the view had already left, and data-full kept
  // sizing the view against the frame's height while inline.
  bridge.fullScreen = function (root, button, say) {
    function full() { return bridge.hostContext.displayMode === "fullscreen"; }
    function sync() {
      button.hidden = !bridge.canDisplay("fullscreen");
      root.dataset.full = full() ? "true" : "false";
      say(full());
    }
    function set(mode) { return bridge.requestDisplayMode(mode).then(sync, sync); }
    bridge.onHostContext(sync);
    button.onclick = function () { set(full() ? "inline" : "fullscreen"); };
    // refresh() says the words again, and is what a view calls once the host has answered.
    return { refresh: sync, set: set, full: full };
  };

  // --- compact or wide -----------------------------------------------------------------------
  // ``root`` takes data-layout: "wide" when the view is at least WIDE_MIN px wide, "compact"
  // otherwise, which the view's stylesheet reads. The width is the host's
  // containerDimensions.width when it sends a number, and the document's own otherwise (Kiro
  // CLI sends none). The display mode does not enter it: it decides who owns the height
  // (data-full), and a full screen can be narrow — Claude reports fullscreen for a side panel
  // that opens at about half the chat width — so a narrow one is the compact view at the
  // panel's full height. 1024 px is wider than a chat column (600–800 px), where a page-wide
  // grid of every style would be a card as tall as a page, and is where the Web UI's styles
  // page reaches its widest grid. ``onChange(layout)`` is called when it changes, not on every
  // resize. Returns refresh(), which measures again, and layout(), which reads it.
  // The document's own width is the frame's, innerWidth, and not the root's clientWidth,
  // which is a classic scrollbar narrower once the document scrolls. The wide gallery has no
  // height cap and the compact one has: in a frame within a scrollbar of 1024 px, on a host
  // that caps the frame's height, the wide gallery overflowed, its scrollbar took the width
  // under WIDE_MIN, the capped compact gallery fitted and lost the scrollbar, and the two
  // took turns.
  //: The narrowest view laid out as a page, in px.
  bridge.WIDE_MIN = 1024;
  bridge.layout = function (root, onChange) {
    function width() {
      var dims = bridge.hostContext.containerDimensions;
      var given = dims && dims.width;
      return typeof given === "number" && isFinite(given) ? given : window.innerWidth;
    }
    function layout() { return root.dataset.layout; }
    function refresh() {
      var next = width() >= bridge.WIDE_MIN ? "wide" : "compact";
      if (next === layout()) return;
      root.dataset.layout = next;
      if (onChange) onChange(next);
    }
    new ResizeObserver(refresh).observe(document.documentElement);
    bridge.onHostContext(refresh);
    // The host context of ui/initialize replaces the one the view started with, and calls no
    // handler.
    bridge.ready.then(refresh, function () {});
    refresh();
    return { refresh: refresh, layout: layout };
  };

  // --- a panel that hangs from a button ------------------------------------------------------
  // Language and colour theme are settings, not things to reach for while reading, so every
  // view keeps them behind one button. The panel hangs from the right edge of that button and
  // opens leftwards, which can still reach outside a narrow view on either side, so it is
  // measured when it opens and moved in by what is outside. Anywhere else in the view, and
  // Escape, closes it.
  //: How close the panel may come to the edge of the view, in px.
  var PANEL_EDGE = 8;
  bridge.menu = function (button, panel) {
    function open(on) {
      panel.hidden = !on;
      panel.style.transform = "";
      button.setAttribute("aria-expanded", on ? "true" : "false");
      if (on) {
        var box = panel.getBoundingClientRect(), room = document.documentElement.clientWidth;
        var shift = Math.max(0, PANEL_EDGE - box.left) - Math.max(0, box.right - (room - PANEL_EDGE));
        if (shift) panel.style.transform = "translateX(" + Math.round(shift) + "px)";
      }
      bridge.reportSize();
    }
    button.onclick = function (event) {
      event.stopPropagation();
      open(panel.hidden);
    };
    panel.onclick = function (event) { event.stopPropagation(); };
    document.addEventListener("click", function () { if (!panel.hidden) open(false); });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && !panel.hidden) open(false);
    });
    return { open: open };
  };

  // --- one slide of a style -----------------------------------------------------------------
  // A style is one document of sample slides, and a view shows it a slide at a time, from the
  // parts app_action cuts it into: {head, prelude, slides}, or the document whole. The gallery
  // draws a card's picture and "All slides" with this, and the deck viewer the deck's own art
  // direction, so a style looks the same wherever it is shown. ``styleSlide(parts, i, title)``
  // is a box (.style-slide, base.css) with slide ``i`` in a frame named ``title``: a style
  // is static HTML, so the frame has no scripts and no origin, and it is drawn at the size a
  // style is written at and scaled to the box's width. Without parts it is the empty box, for
  // a picture that is on its way.
  //
  // The frame's document opens with the style frames' policy (``style-frame`` in
  // engine/html/outer_page_csp.json, put in where the view is served): no script and no
  // request of any kind, whatever the style holds. It goes before every character of the
  // style, after a doctype the document starts with (so the style keeps its rendering mode),
  // and a policy can be added to but never loosened.
  var STYLE_FRAME_META = '<meta http-equiv="Content-Security-Policy" content="' + "__SDPM_STYLE_FRAME_CSP__" + '">';
  // Only what an HTML parser skips before a doctype, and the doctype token itself (it ends at
  // the first ">"); anything else and the policy goes first.
  var LEADING_DOCTYPE = /^[\t\n\f\r ]*<!doctype[^>]*>/i;
  function styleFrameDoc(doc) {
    var m = LEADING_DOCTYPE.exec(doc), at = m ? m[0].length : 0;
    return doc.slice(0, at) + STYLE_FRAME_META + doc.slice(at);
  }
  var STYLE_RESET = "<style data-preview-reset>html,body{margin:0!important;padding:0!important;zoom:1!important;overflow:hidden!important}.slide{margin:0 auto!important}</style>";
  var STYLE_WIDTH = 1920;
  bridge.styleSlide = function (parts, i, title) {
    var box = document.createElement("div");
    box.className = "style-slide";
    if (!parts) return box;
    var frame = document.createElement("iframe");
    frame.setAttribute("sandbox", "");
    frame.setAttribute("title", title);
    frame.setAttribute("tabindex", "-1");
    frame.srcdoc = styleFrameDoc(parts.whole ? parts.slides[0]
      : "<!DOCTYPE html><html><head>" + parts.head + STYLE_RESET + "</head><body>" + parts.prelude + parts.slides[i] + "</body></html>");
    box.appendChild(frame);
    new ResizeObserver(function () { frame.style.transform = "scale(" + (box.clientWidth / STYLE_WIDTH) + ")"; }).observe(box);
    return box;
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

  // Every change the host makes to the context, including the ones the view did not ask for: a
  // host ends full screen by itself (Esc, its own control) and says so only here. A view that
  // reads displayMode when it requests a mode would go on showing the mode it asked for, and
  // style itself for a frame the host has already resized.
  bridge.onHostContext = function (fn) {
    hostContextHandlers.push(fn);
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
    if (held) { owed = true; return; }
    // Measured with no scrollbar of the view's own beside the content, also while the page
    // scrolls (see "the view's own scrollbar" below): the size a view asks for must not
    // depend on whether the host gave it. The page is put back where the reader had it: a
    // content that is shorter without the scrollbar (text that wraps beside one) would
    // otherwise leave a page scrolled to its end that much higher up.
    var root = document.documentElement, at = root.scrollTop;
    if (scrolls) root.style.overflowY = "hidden";
    var box = document.body.getBoundingClientRect();
    var width = Math.ceil(Math.max(box.width, document.body.scrollWidth));
    var height = Math.ceil(Math.max(box.height, document.body.scrollHeight));
    if (scrolls) { root.style.overflowY = ""; root.scrollTop = at; }
    if (width === lastWidth && height === lastHeight) return;
    lastWidth = width;
    lastHeight = height;
    bridge.notify("ui/notifications/size-changed", { width: width, height: height });
    // The host has a size to apply: give it the time to, before the page scrolls instead.
    if (!scrolls) waitForFrame();
  };

  // A frame the host has just resized is, as often as not, a host changing the display mode,
  // and it says which in a message that can reach the view after the resize does. A size
  // measured in between is the inline one, reported into a frame the host has just taken for
  // itself. So after a resize a report waits its turn behind the messages already on their
  // way, and is made then if it is still one to make. A view as tall as its content from the
  // first frame is resized by its host far more often than one that was 141 px, which is how
  // this showed: "size 738 in fullscreen", once in a dozen runs.
  var held = false;
  var owed = false;
  window.addEventListener("resize", function () {
    if (held) return;
    held = true;
    setTimeout(function () {
      held = false;
      if (owed) { owed = false; bridge.reportSize(); }
    }, 0);
  });

  // --- the view's own scrollbar ---------------------------------------------------------------
  // A view reports its content's height and the host makes the frame that tall, so inline
  // there is nothing to scroll, and a scrollbar is only ever a moment's: the content grew and
  // the frame has not caught up. Where a scrollbar takes room (Windows, Linux, a Mac with a
  // mouse) that moment stuck. The bar narrowed the view by its 15 px, a narrower slide is a
  // shorter one, the shorter content fitted the frame, and the browser kept the bar it had
  // added: a scrollbar beside a view with nothing to scroll, and a view 8 px shorter than the
  // same view reached another way — the Brief tab was 553 px opened first and 561 px after
  // the Slides tab.
  //
  // So the page does not scroll while the frame can be expected to fit, and does once it is
  // plain that it will not. A host whose frame is fixed, or has a ceiling (some hosts cap it,
  // at 1200 px for example), has SCROLL_AFTER ms to apply a size; content still cut off after
  // that scrolls as any page does. A resize is the host applying a size, and starts that wait
  // again. In full screen the host owns the height, and the page scrolls.
  //
  // While the page scrolls, the size reported is still the content's without the scrollbar
  // (reportSize sets it aside to measure). Reported as it stood, the content beside its own
  // scrollbar is those 8 px shorter, and a ceiling within 8 px under the view's height made
  // that a loop: cut off at the ceiling, the page scrolled and reported the shorter size; the
  // host shrank the frame to it; the resize put the page back to not scrolling, and it
  // reported the taller size, which the host cut off at the ceiling again. About six sizes a
  // second, for as long as the view was open, with the frame moving under them. A content
  // that really is shorter (a list put back under its cap) measures shorter either way, so
  // it is reported and the frame comes back down.
  //: How long a host has to apply a reported size before the page scrolls instead, in ms.
  var SCROLL_AFTER = 300;
  var scrolls = false;
  var frameTimer = null;
  function pageScrolls(on) {
    scrolls = on;
    document.documentElement.style.overflowY = on ? "" : "hidden";
  }
  function waitForFrame() {
    clearTimeout(frameTimer);
    frameTimer = setTimeout(function () {
      var room = document.documentElement.clientHeight;
      if (Math.ceil(document.body.getBoundingClientRect().height) > room + 1) pageScrolls(true);
    }, SCROLL_AFTER);
  }
  // The frame is another size, or the display mode is another: start from "it fits" again.
  function frameChanged() {
    clearTimeout(frameTimer);
    if (bridge.hostContext.displayMode === "fullscreen") { pageScrolls(true); return; }
    pageScrolls(false);
    waitForFrame();
  }
  window.addEventListener("resize", frameChanged);
  // From the first frame: a view measures itself as its script runs, before the document has
  // finished loading, and a scrollbar there for that one measurement is a first size 8 px out.
  pageScrolls(false);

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
      applyHostStyles();
      // The view restyles itself for the mode first, so what is measured next is the layout
      // it will keep.
      hostContextHandlers.forEach(function (fn) { fn(bridge.hostContext); });
      // Only a change of mode: a host that says its theme again has not touched the frame.
      if (wasFullscreen !== (bridge.hostContext.displayMode === "fullscreen")) frameChanged();
      // A host may put the view back inline without the view asking.
      if (wasFullscreen && bridge.hostContext.displayMode !== "fullscreen") remeasure();
      return;
    }
    if (m.id != null && m.method) send({ jsonrpc: "2.0", id: m.id, result: {} }); // ui/resource-teardown, ping
  });

  document.addEventListener("DOMContentLoaded", function () {
    frameChanged();
    new ResizeObserver(bridge.reportSize).observe(document.body);
  });

  bridge.ready = bridge.request("ui/initialize", {
    appInfo: { name: document.documentElement.dataset.app || "sdpm", version: "1" },
    appCapabilities: { availableDisplayModes: ["inline", "fullscreen"] },
    protocolVersion: "2026-01-26"
  }).then(function (r) {
    bridge.hostCapabilities = (r && r.hostCapabilities) || {};
    bridge.hostContext = (r && r.hostContext) || {};
    applyHostStyles();
    frameChanged();
    bridge.notify("ui/notifications/initialized", {});
    return r;
  });

  window.sdpmBridge = bridge;
})();
