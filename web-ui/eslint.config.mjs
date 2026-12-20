// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import nextConfig from "eslint-config-next"

/**
 * What else reaches outside a document, for the deck surface and the deck viewer alike (beside
 * storage, fetch, sockets and the other windows each layer lists): a stream from a server, a
 * worker, a channel to other documents of the origin, the frames around or inside the window,
 * and a message to the window itself. Also refused: navigator.sendBeacon.
 */
const REACH = ["EventSource", "Worker", "SharedWorker", "BroadcastChannel", "frames", "frameElement", "postMessage"]

const eslintConfig = [
  {
    ignores: ["node_modules/**", "build/**", "delete/**", "tmp/**", ".next/**"],
  },
  // Base Next.js config (react, hooks, import, jsx-a11y, @next/next)
  nextConfig[0],
  // Downgrade set-state-in-effect to warning (valid patterns: fetch loading, dialog reset)
  // Disable no-img-element (project uses dynamic URLs from API / S3 signed URLs)
  {
    rules: {
      "react-hooks/set-state-in-effect": "warn",
      "react-hooks/refs": "warn",
      "react-hooks/immutability": "warn",
      "@next/next/no-img-element": "off",
    },
  },
  // TypeScript config with rule overrides
  {
    ...nextConfig[1],
    rules: {
      ...nextConfig[1].rules,
      "@typescript-eslint/no-explicit-any": "warn",
      "@typescript-eslint/no-unused-vars": "warn",
    },
  },
  // Next.js default ignores
  ...(nextConfig.length > 2 ? nextConfig.slice(2) : []),
  // Local ACP layers (lib/local): dependencies point one way, and kiro-cli's engine differences
  // stay in acp/engines/<id>/. One block per file group: a later block that matches a file
  // replaces an earlier block's options for this rule.
  ...localAcpLayers(),
  // The deck surface (src/deck-surface) talks to what is outside it through its ports alone.
  ...deckSurfaceLayer(),
  // The MCP Apps deck viewer's outer part (views/) reaches its host through bridge.js alone.
  ...deckViewerLayer(),
]

function restrict(files, patterns, ignores = []) {
  // What is outside the deck surface enters it through its index, or through comments/limits
  // (no React: server code may import it). Part of every block of this rule outside the surface.
  const surfaceInternals = {
    regex: "(^|/)deck-surface/(?!comments/limits$).",
    message: "Import the deck surface from \"@/deck-surface\" (or \"@/deck-surface/comments/limits\" in server code), not from a file inside it.",
  }
  return {
    files,
    ignores,
    rules: { "@typescript-eslint/no-restricted-imports": ["error", { patterns: [...patterns, surfaceInternals] }] },
  }
}

function localAcpLayers() {
  const L = "src/lib/local"
  const TESTS = ["**/*.test.ts", "**/*.test.tsx", "src/test/**"]
  const engines = { regex: "(^|/)engines(/|$)", message: "Only acp/engine.ts (the registry) imports an engine adapter." }
  const registry = { regex: "(^|/)engine$", message: "The engine registry loads the engine adapters; only hosts.ts uses it." }
  const processManager = { regex: "(^|/)acp-process$", message: "The chat registry depends on this layer, not the other way round." }
  const transport = { regex: "(^|/)acp/transport$", message: "Only hosts.ts and the engine adapters speak to the transport." }
  const chat = { regex: "(^|/)chat$", message: "hosts.ts knows chats only as SessionSinks." }
  const bridge = { regex: "(^|/)sse-bridge$", message: "The SSE bridge is the outermost layer of lib/local." }
  const routes = { regex: "^@/app/", message: "lib/local does not import API routes." }
  const conversation = { regex: "(^|/)conversation(/(compose|tools|steer|turn|index))?$", message: "An engine adapter outputs LocalEvents; the conversation model is not its dependency." }
  const conversationEvents = { regex: "(^|/)conversation/events$", allowTypeImports: true, message: "An engine adapter imports only the LocalEvent types." }
  return [
    restrict(["src/**/*.ts", "src/**/*.tsx"], [engines], [
      `${L}/acp/engine.ts`, `${L}/acp/engines/**`, `${L}/conversation/**`, `${L}/sse-bridge.ts`, "src/deck-surface/**", ...TESTS,
    ]),
    restrict([`${L}/acp/engine.ts`], []),
    restrict([`${L}/conversation/**/*.ts`, `${L}/sse-bridge.ts`], [engines, registry, processManager, transport, bridge, routes], TESTS),
    restrict([`${L}/acp/transport.ts`, `${L}/acp/schema.ts`, `${L}/acp/process-tree.ts`], [
      { regex: "(^|/)conversation(/|$)", message: "The transport knows JSON-RPC, not the conversation." },
      engines, registry, processManager, bridge,
    ]),
    restrict([`${L}/hosts.ts`], [engines, processManager, chat, bridge, routes, conversation], TESTS),
    // The registry and the chats reach kiro-cli only through hosts.ts (types excepted).
    restrict([`${L}/acp-process.ts`], [engines, { ...registry, allowTypeImports: true }, { ...transport, allowTypeImports: true }, bridge, routes], TESTS),
    restrict([`${L}/chat.ts`], [engines, { ...registry, allowTypeImports: true }, { ...transport, allowTypeImports: true }, bridge, routes, processManager], TESTS),
    restrict([`${L}/compose-run.ts`], [engines, { ...registry, allowTypeImports: true }, { ...transport, allowTypeImports: true }, bridge, routes, processManager], TESTS),
    restrict([`${L}/acp/engines/v2/**/*.ts`], [
      { regex: "(^|/)v3(/|$)", message: "An engine adapter does not depend on another engine." },
      processManager, bridge, routes, conversation, conversationEvents,
    ], TESTS),
    restrict([`${L}/acp/engines/v3/**/*.ts`], [
      { regex: "(^|/)v2(/|$)", message: "An engine adapter does not depend on another engine." },
      processManager, bridge, routes, conversation, conversationEvents,
    ], TESTS),
  ]
}

/**
 * The deck surface is drawn by the Web UI's page and, later, inside an MCP Apps view: a
 * sandboxed frame with no storage, no network and no way to open a window. So the surface
 * reaches none of those itself; whatever is outside passes them in as ports
 * (src/deck-surface/ports.ts). These rules stop a breach where it is written, not in the
 * frame where it would first fail. Tests and src/deck-surface/testing are not held to them.
 */
function deckSurfaceLayer() {
  const S = "src/deck-surface"
  const files = [`${S}/**/*.ts`, `${S}/**/*.tsx`]
  const ignores = [`${S}/**/*.test.ts`, `${S}/**/*.test.tsx`, `${S}/testing/**`]
  const PACKAGES = ["react", "react/jsx-runtime", "next-intl", "lucide-react", "react-textarea-autosize"]
  // Refused: anything but a listed package, "@/deck-surface/…" or "./…"; and any of those with a ".." segment in it.
  const allowed = (packages) =>
    `^(?!(?:${packages.map((name) => name.replace("/", "\\/")).join("|")})$|@\\/deck-surface(?:\\/|$)|\\.\\/)|(?:^|\\/)\\.\\.(?:\\/|$)`
  const imports = (packages) => ({
    "@typescript-eslint/no-restricted-imports": ["error", {
      patterns: [{
        regex: allowed(packages),
        message:
          `The deck surface imports only ${packages.join(", ")}, "@/deck-surface/…" and files beside or below the importing one ("./…"). ` +
          "What it needs from outside comes in as a port (src/deck-surface/ports.ts).",
      }],
    }],
  })
  const port = (what) => `${what} is not the deck surface's to reach: it comes in as a port (src/deck-surface/ports.ts).`
  const GLOBALS = ["localStorage", "sessionStorage", "indexedDB", "fetch", "XMLHttpRequest", "WebSocket", "open", "parent", "top", "opener", ...REACH]
  const PROPERTIES = [
    ...["localStorage", "sessionStorage", "indexedDB", "fetch", "XMLHttpRequest", "WebSocket", "open", "parent", "top", "opener", ...REACH]
      .flatMap((property) => ["window", "globalThis", "self"].map((object) => ({ object, property }))),
    { object: "document", property: "cookie" },
    { object: "navigator", property: "clipboard" },
    { object: "navigator", property: "sendBeacon" },
  ]
  const framesOnly = "The surface talks only to a sandboxed frame it made, through ui/SandboxFrame.tsx; it never talks to the window that hosts it."
  const markup = "Markup from outside is drawn through slides/safeSvg.ts or a sandboxed frame (ui/SandboxFrame.tsx), never as HTML of the surface's own document."
  const MESSAGING = [
    { selector: "CallExpression[callee.property.name='postMessage']", message: framesOnly },
    { selector: "CallExpression[callee.property.name='addEventListener'][arguments.0.value='message']", message: framesOnly },
    { selector: "AssignmentExpression[left.property.name='onmessage']", message: framesOnly },
    // A frame's messages reach the surface only through SandboxFrame's own onMessage, which checks the sender.
    { selector: "JSXOpeningElement[name.name!='SandboxFrame'] > JSXAttribute[name.name='onMessage']", message: framesOnly },
  ]
  const FRAME = [{ selector: "JSXOpeningElement[name.name='iframe']", message: framesOnly }]
  const MARKUP = [
    { selector: "JSXAttribute[name.name='dangerouslySetInnerHTML']", message: markup },
    { selector: "Property[key.name='dangerouslySetInnerHTML']", message: markup },
    { selector: "AssignmentExpression[left.property.name=/^(innerHTML|outerHTML)$/]", message: markup },
    { selector: "CallExpression[callee.property.name='insertAdjacentHTML']", message: markup },
  ]
  // The surface's code is all there when it is drawn: a view has no network to load more from.
  const LAZY = [{ selector: "ImportExpression", message: "The deck surface loads no code lazily: import it at the top of the file." }]
  // Words come from the messages (useTranslations), in attributes too. react/jsx-no-literals ignores props
  // (or every className would be flagged), so the attributes that hold words are named here, and a string
  // written as a child in braces. A key's name, a separator dot and the @ of a mention are not words.
  const words = "Words come from useTranslations"
  const WORD_ATTRIBUTES = "JSXAttribute[name.name=/^(aria-label|title|placeholder|alt)$/]"
  const WORDS = [
    { selector: `${WORD_ATTRIBUTES} > Literal[value=/\\S/]`, message: words },
    { selector: `${WORD_ATTRIBUTES} > JSXExpressionContainer > Literal[value=/\\S/]`, message: words },
    { selector: `${WORD_ATTRIBUTES} > JSXExpressionContainer > TemplateLiteral[expressions.length=0]`, message: words },
    ...["JSXElement", "JSXFragment"].map((parent) => ({
      selector: `${parent} > JSXExpressionContainer > Literal[value=/\\S/]:not([value=/^(C|·|@)$/])`,
      message: words,
    })),
  ]
  const syntax = (selectors) => ({ "no-restricted-syntax": ["error", ...selectors] })
  return [
    {
      files,
      ignores,
      rules: {
        ...imports(PACKAGES),
        "no-restricted-globals": ["error", ...GLOBALS.map((name) => ({ name, message: port(name) }))],
        "no-restricted-properties": ["error", ...PROPERTIES.map((entry) => ({ ...entry, message: port(`${entry.object}.${entry.property}`) }))],
        ...syntax([...MESSAGING, ...FRAME, ...MARKUP, ...LAZY, ...WORDS]),
        // Words come from the messages (useTranslations). A key's name, a separator dot and the @ of a mention are not words.
        "react/jsx-no-literals": ["error", { noStrings: false, allowedStrings: ["C", "·", "@"], ignoreProps: true }],
      },
    },
    // The one file that speaks to a frame, the one that parses markup, the one that calls marked.
    // These blocks replace no-restricted-syntax for their file, so they repeat every list but the one they lift.
    { files: [`${S}/ui/SandboxFrame.tsx`], rules: syntax([...MARKUP, ...LAZY, ...WORDS]) },
    { files: [`${S}/slides/safeSvg.ts`], rules: syntax([...MESSAGING, ...FRAME, ...LAZY, ...WORDS]) },
    { files: [`${S}/markdown/tokens.ts`], rules: imports([...PACKAGES, "marked"]) },
  ]
}

/**
 * The MCP Apps deck viewer's outer part (views/deck-viewer) is built into one document that a
 * host draws in a sandboxed frame. It draws the deck surface around the host's bridge
 * (bridge.js, put into the document by the server as `window.sdpmBridge`): what it reaches is
 * the host, through that bridge, and only views/deck-viewer/host.ts reads it. It takes the
 * surface from its index alone, and React, next-intl and the surface's own packages, nothing
 * of the Web UI. The lists are this layer's own (not deckSurfaceLayer()'s), so the two change
 * apart, but for REACH, which both refuse. Tests and their helpers (testing/) are not held to them.
 */
function deckViewerLayer() {
  const V = "views"
  const files = [`${V}/**/*.ts`, `${V}/**/*.tsx`]
  const ignores = [`${V}/**/*.test.ts`, `${V}/**/*.test.tsx`, `${V}/**/testing/**`]
  const PACKAGES = ["react", "react/jsx-runtime", "react-dom/client", "next-intl", "lucide-react", "react-textarea-autosize"]
  // Refused unless the specifier is one of the packages, exactly "@/deck-surface", or "./…"
  // with no ".." segment; `extra` are more specifiers allowed as they are written (regexes).
  const allowed = (extra) =>
    `^(?!(?:${[...PACKAGES.map((name) => name.replace("/", "\\/")), "@\\/deck-surface", ...extra].join("|")})$|\\.\\/(?!(?:.*\\/)?\\.\\.(?:\\/|$)))`
  const imports = (extra = []) => ({
    "@typescript-eslint/no-restricted-imports": ["error", {
      patterns: [{
        regex: allowed(extra),
        message:
          `The deck viewer imports only ${PACKAGES.join(", ")}, "@/deck-surface" and files beside or below the importing one ("./…"). ` +
          "The host is reached through host.ts; the deck is drawn by the surface.",
      }],
    }],
  })
  const host = (what) => `${what} is not the deck viewer's to reach: the host is reached through bridge.js, in host.ts.`
  const GLOBALS = ["localStorage", "sessionStorage", "indexedDB", "fetch", "XMLHttpRequest", "WebSocket", "parent", "top", "opener", ...REACH]
  const PROPERTIES = [
    ...["localStorage", "sessionStorage", "indexedDB", "fetch", "XMLHttpRequest", "WebSocket", "open", "parent", "top", "opener", ...REACH]
      .flatMap((property) => ["window", "globalThis", "self"].map((object) => ({ object, property }))),
    { object: "document", property: "cookie" },
    { object: "navigator", property: "clipboard" },
    { object: "navigator", property: "sendBeacon" },
  ]
  const BRIDGE = { object: "window", property: "sdpmBridge" }
  const properties = (list) => ({
    "no-restricted-properties": ["error", ...list.map((entry) => ({
      ...entry,
      message: entry === BRIDGE
        ? "Only views/deck-viewer/host.ts reads window.sdpmBridge; everything else asks the host it made."
        : host(`${entry.object}.${entry.property}`),
    }))],
  })
  const bridgeOnly = "The view talks to its host through bridge.js (host.ts), never by messages of its own."
  const markup = "The view draws markup from outside through the deck surface, never as HTML of its own document."
  return [
    {
      files,
      ignores,
      rules: {
        ...imports(),
        "no-restricted-globals": ["error", ...GLOBALS.map((name) => ({ name, message: host(name) }))],
        ...properties([...PROPERTIES, BRIDGE]),
        "no-restricted-syntax": ["error",
          { selector: "CallExpression[callee.property.name='postMessage']", message: bridgeOnly },
          { selector: "CallExpression[callee.property.name='addEventListener'][arguments.0.value='message']", message: bridgeOnly },
          { selector: "AssignmentExpression[left.property.name='onmessage']", message: bridgeOnly },
          { selector: "JSXAttribute[name.name='onMessage']", message: bridgeOnly },
          { selector: "JSXOpeningElement[name.name='iframe']", message: markup },
          { selector: "JSXAttribute[name.name='dangerouslySetInnerHTML']", message: markup },
          { selector: "Property[key.name='dangerouslySetInnerHTML']", message: markup },
          { selector: "AssignmentExpression[left.property.name=/^(innerHTML|outerHTML)$/]", message: markup },
          { selector: "CallExpression[callee.property.name='insertAdjacentHTML']", message: markup },
          { selector: "ImportExpression", message: "The view is one document: everything it runs is in its bundle, imported statically." },
        ],
        // Words come from the messages (useTranslations).
        "react/jsx-no-literals": ["error", { noStrings: false, allowedStrings: [], ignoreProps: true }],
      },
    },
    // The one file that reads the bridge, and the one that takes the words from the Web UI's messages.
    { files: [`${V}/deck-viewer/host.ts`], rules: properties(PROPERTIES) },
    { files: [`${V}/deck-viewer/messages.ts`], rules: imports(["\\.\\.\\/\\.\\.\\/messages\\/(?:en|ja)\\.json"]) },
  ]
}

export default eslintConfig
