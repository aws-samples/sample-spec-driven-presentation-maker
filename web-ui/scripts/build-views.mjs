// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * Build the MCP Apps views written in React into ONE document each (design §4.4).
 *
 * Today one view: web-ui/views/deck-viewer (the deck viewer's outer part around the deck surface)
 * becomes sdpm/sdpm/tools/apps/views/built/deck-viewer.html, with the notices of the npm packages
 * it bundles in deck-viewer.licenses.txt next to it.
 *
 *   make views                                  (= cd web-ui && npm run build:views)
 *   npm run build:views -- --check              compare with the committed files, write neither
 *   npm run build:views -- --sourcemap          also print the JS bytes per package
 *
 * Two Vite passes (library mode, one IIFE). The first collects the bundle's module ids: its
 * web-ui/src and web-ui/views files go into views/<view>/.sources.css as Tailwind @source lines
 * (so the CSS holds the utilities of exactly those files; gitignored, and written by --check
 * too, since the second pass reads it), its node_modules packages make the licence list. The
 * second is the build. Before anything is written the JS and CSS are checked:
 * nothing may end their element or open an HTML comment (`</script` and `<!--` are escaped in the
 * JS, which must still parse), nothing may look like one of the server's marks (`__SDPM_`), and
 * every URL-like string must be in scripts/view-url-allowlist.json, which in turn lists only what
 * the bundle holds (`optional` entries aside; `count` ones exactly that many times). The document is the view's
 * template.html cut at its three marks and joined with the host theme, the CSS and the JS. Any
 * failure: the reason on stderr, exit 1, neither file touched.
 *
 * The outputs are committed: the Python package, the installer's checkout (no Node with
 * --mcp-only) and the remote image serve them as they are. The build is byte-identical on rerun;
 * CI runs --check and fails when a source changed and `make views` was not run.
 */
import fs from "node:fs"
import os from "node:os"
import path from "node:path"
import { fileURLToPath } from "node:url"
import vm from "node:vm"
import zlib from "node:zlib"
import { build } from "vite"
import tailwindcss from "@tailwindcss/postcss"

const scripts = path.dirname(fileURLToPath(import.meta.url))
const webui = path.resolve(scripts, "..")
const src = path.join(webui, "src")
const viewsRoot = path.join(webui, "views")
const builtDir = path.resolve(webui, "../sdpm/sdpm/tools/apps/views/built")
const BUILT_REL = "sdpm/sdpm/tools/apps/views/built"

const VIEWS = [
  {
    name: "deck-viewer",
    dir: path.join(viewsRoot, "deck-viewer"),
    entry: "main.tsx",
    template: "template.html",
    hostTheme: "host-theme.css",
    global: "sdpmDeckViewer",
  },
]
const MARKS = ["<!--@host-theme-->", "<!--@surface-css-->", "<!--@surface-js-->"]
const LICENCE_FILE = /^(licen[cs]e|copying)(\..*)?$/i
const RULE = "=".repeat(64)

const USAGE = "usage: node scripts/build-views.mjs [--check] [--sourcemap]"
const flags = process.argv.slice(2)
for (const flag of flags) {
  if (flag !== "--check" && flag !== "--sourcemap") {
    console.error(USAGE)
    process.exit(2)
  }
}
const check = flags.includes("--check")
const sourcemap = flags.includes("--sourcemap")

class BuildError extends Error {}

/** Code-unit order: the same on every machine, whatever the locale. */
const byText = (a, b) => (a < b ? -1 : a > b ? 1 : 0)

/** Versions in numeric order where both parts are numbers (1.10.0 after 1.9.0). */
function byVersion(a, b) {
  const pa = a.split(/[.+-]/)
  const pb = b.split(/[.+-]/)
  for (let i = 0; i < Math.max(pa.length, pb.length); i++) {
    const x = pa[i] ?? ""
    const y = pb[i] ?? ""
    if (x === y) continue
    if (/^\d+$/.test(x) && /^\d+$/.test(y)) return Number(x) - Number(y)
    return byText(x, y)
  }
  return 0
}

const posix = (p) => p.split(path.sep).join("/")
const cleanId = (id) => id.replace(/^\0/, "").split("?")[0]
const gz = (s) => zlib.gzipSync(Buffer.from(s), { level: 9 }).length
const tidy = (text) =>
  text.replace(/\r\n?/g, "\n").split("\n").map((l) => l.replace(/\s+$/, "")).join("\n").replace(/\n+$/, "")

async function pass(view, out, withMap, collect) {
  const dropped = []
  await build({
    configFile: false,
    root: view.dir,
    logLevel: "warn",
    define: { "process.env.NODE_ENV": JSON.stringify("production") },
    css: { postcss: { plugins: [tailwindcss({ base: view.dir })] } },
    resolve: { alias: [{ find: "@", replacement: src }] },
    plugins: collect
      ? [{
          name: "sdpm-view-modules",
          generateBundle(_options, bundle) {
            for (const chunk of Object.values(bundle)) {
              if (chunk.type === "chunk") collect.push(...(chunk.moduleIds ?? Object.keys(chunk.modules)))
            }
          },
        }]
      : [],
    build: {
      outDir: out,
      emptyOutDir: true,
      sourcemap: withMap,
      lib: {
        entry: path.join(view.dir, view.entry),
        formats: ["iife"],
        name: view.global,
        fileName: () => "surface.js",
        cssFileName: "surface",
      },
      rolldownOptions: {
        onwarn(warning, warn) {
          // React's "use client" lines mean nothing in one bundle; every other warning is shown.
          if (warning.code === "MODULE_LEVEL_DIRECTIVE") { dropped.push(warning.id || ""); return }
          warn(warning)
        },
      },
    },
  })
  return dropped.length
}

/** The package's root: the path up to and including the last node_modules/<name> (or @scope/name). */
function packageRoot(id) {
  const parts = id.split("/")
  const at = parts.lastIndexOf("node_modules")
  if (at < 0 || at + 1 >= parts.length) return null
  const end = parts[at + 1].startsWith("@") ? at + 3 : at + 2
  return parts.slice(0, end).join("/")
}

function licences(view, roots) {
  const seen = new Map()
  const problems = []
  for (const root of roots) {
    const meta = JSON.parse(fs.readFileSync(path.join(root, "package.json"), "utf8"))
    const key = `${meta.name}@${meta.version}`
    if (seen.has(key)) continue
    const licence = typeof meta.license === "string" ? meta.license : null
    if (!licence) { problems.push(`${key}: no "license" field in package.json`); continue }
    const file = fs.readdirSync(root).sort(byText).find((f) => LICENCE_FILE.test(f) && fs.statSync(path.join(root, f)).isFile())
    let text
    let note = null
    if (file) {
      text = fs.readFileSync(path.join(root, file), "utf8")
    } else {
      const standard = path.join(scripts, "license-texts", `${licence}.txt`)
      if (!fs.existsSync(standard)) { problems.push(`${key}: no licence file and no scripts/license-texts/${licence}.txt`); continue }
      text = fs.readFileSync(standard, "utf8")
      const repo = typeof meta.repository === "string" ? meta.repository : meta.repository?.url
      note = `Note: the package has no licence file; this is the standard ${licence} text. Source: ${repo || "(package.json names no repository)"}`
    }
    seen.set(key, { name: meta.name, version: meta.version, licence, note, text: tidy(text) })
  }
  if (problems.length) throw new BuildError(`${view.name}: these packages cannot be given a licence notice:\n  ${problems.join("\n  ")}`)
  const packages = [...seen.values()].sort((a, b) => byText(a.name, b.name) || byVersion(a.version, b.version))
  const lines = [
    `Third-party npm packages bundled (minified) into ${view.name}.html, with their licences.`,
    "Generated by web-ui/scripts/build-views.mjs; do not edit, run `make views`.",
  ]
  for (const p of packages) {
    lines.push("", RULE, `${p.name} ${p.version}`, `License: ${p.licence}`)
    if (p.note) lines.push(p.note)
    lines.push("", p.text)
  }
  return { packages, text: tidy(lines.join("\n")) + "\n" }
}

function checkText(view, js, css) {
  const allow = JSON.parse(fs.readFileSync(path.join(scripts, "view-url-allowlist.json"), "utf8"))
  const allowed = new Set(allow.allowed.map((a) => a.text))
  const reasons = []
  if (/<\/style/i.test(css)) reasons.push("the CSS contains </style")
  if (js.includes("__SDPM_")) reasons.push("the JS contains __SDPM_ (a mark the server fills in)")
  if (css.includes("__SDPM_")) reasons.push("the CSS contains __SDPM_ (a mark the server fills in)")
  const times = new Map()
  for (const [what, text] of [["JS", js], ["CSS", css]]) {
    const found = text.match(new RegExp(allow.pattern, "g")) ?? []
    for (const u of found) times.set(u, (times.get(u) ?? 0) + 1)
    const urls = [...new Set(found)].filter((u) => !allowed.has(u)).sort(byText)
    for (const u of urls) reasons.push(`the ${what} contains ${u}, which is not in scripts/view-url-allowlist.json`)
  }
  // The list says what the bundle holds: an entry it does not hold goes (unless it may come and
  // go with a version), and an entry with a count is held exactly that many times.
  for (const entry of allow.allowed) {
    const n = times.get(entry.text) ?? 0
    if (entry.count !== undefined ? n !== entry.count : n === 0 && !entry.optional) {
      reasons.push(`the JS and CSS contain ${entry.text} ${n} time(s), and scripts/view-url-allowlist.json says ${entry.count ?? "at least 1"}`)
    }
  }
  if (reasons.length) throw new BuildError(`${view.name}: ${reasons.join("; ")}`)
}

/** The template cut at its marks, in their fixed order, joined with the parts. Never String.replace. */
function assemble(view, template, parts) {
  const pieces = []
  let from = 0
  for (const [i, mark] of MARKS.entries()) {
    const at = template.indexOf(mark)
    if (at < 0 || template.indexOf(mark, at + 1) >= 0) throw new BuildError(`${view.name}: ${view.template} must hold ${mark} exactly once`)
    if (at < from) throw new BuildError(`${view.name}: ${view.template} holds the marks out of order (${MARKS.join(", ")})`)
    pieces.push(template.slice(from, at), parts[i])
    from = at + mark.length
  }
  pieces.push(template.slice(from))
  return pieces.join("")
}

/** Bytes of the generated JS per source package, from the source map's VLQ mappings. */
function breakdown(map, js) {
  const B64 = Object.fromEntries([..."ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"].map((c, i) => [c, i]))
  const vlq = (seg) => {
    const out = []
    let val = 0
    let shift = 0
    for (const ch of seg) {
      const d = B64[ch]
      val += (d & 31) << shift
      if (d & 32) shift += 5
      else { out.push(val & 1 ? -(val >>> 1) : val >>> 1); val = 0; shift = 0 }
    }
    return out
  }
  const pkg = (p) => {
    if (p === null) return "(no source in the map: the JSON messages, bundler glue)"
    p = p.replace(/\\/g, "/")
    if (p.includes("node_modules/")) {
      const rest = p.split("node_modules/").pop().split("/")
      return rest[0].startsWith("@") ? rest.slice(0, 2).join("/") : rest[0]
    }
    if (p.includes("/messages/")) return "web-ui messages"
    const view = p.match(/views\/([^/]+)\//)
    if (view) return `view outer part (views/${view[1]})`
    const m = p.match(/(src\/[^/]+(?:\/[^/]+)?)/)
    return "web-ui " + (m ? m[1] : p)
  }
  const lines = js.split("\n")
  const sizes = new Map()
  let source = 0
  map.mappings.split(";").forEach((line, li) => {
    let col = 0
    const segs = []
    for (const seg of line.split(",").filter(Boolean)) {
      const v = vlq(seg)
      col += v[0]
      if (v.length > 1) source += v[1]
      segs.push([col, v.length > 1 ? source : null])
    }
    const text = lines[li] ?? ""
    segs.forEach(([c, s], i) => {
      const end = i + 1 < segs.length ? segs[i + 1][0] : text.length
      const key = pkg(s === null ? null : map.sources[s])
      sizes.set(key, (sizes.get(key) ?? 0) + Buffer.byteLength(text.slice(c, end)))
    })
  })
  const total = [...sizes.values()].reduce((a, b) => a + b, 0)
  const rows = [...sizes.entries()].sort((a, b) => b[1] - a[1] || byText(a[0], b[0]))
  return [`total ${total}`, ...rows.map(([k, v]) => `${String(v).padStart(8)} ${((v * 100) / total).toFixed(1).padStart(5)}% ${k}`)].join("\n")
}

async function buildView(view) {
  const sourcesFile = path.join(view.dir, ".sources.css")
  const header = "/* written by web-ui/scripts/build-views.mjs: the bundle's files, for Tailwind */\n"
  const out = fs.mkdtempSync(path.join(os.tmpdir(), `sdpm-${view.name}-`))
  try {
    // Pass 1: which files and packages are in the bundle.
    fs.writeFileSync(sourcesFile, header)
    const ids = []
    await pass(view, out, false, ids)
    const clean = [...new Set(ids.map((id) => posix(cleanId(id))))]
    const ours = [posix(src) + "/", posix(viewsRoot) + "/"]
    const files = clean
      .filter((id) => ours.some((p) => id.startsWith(p)) && !id.includes("/node_modules/") && /\.tsx?$/.test(id))
      .sort(byText)
    fs.writeFileSync(sourcesFile, header + files.map((f) => `@source "${path.posix.relative(posix(view.dir), f)}";\n`).join(""))
    const roots = [...new Set(clean.map(packageRoot).filter(Boolean))].sort(byText)

    // Pass 2: the build.
    const useClientWarnings = await pass(view, out, sourcemap, null)
    // With --sourcemap the JS ends in a map comment; without it, it ends at its last statement.
    const rawJs = fs.readFileSync(path.join(out, "surface.js"), "utf8").replace(/\n\/\/# sourceMappingURL=[^\n]*\s*$/, "")
    const css = fs.readFileSync(path.join(out, "surface.css"), "utf8")
    const hostTheme = fs.readFileSync(path.join(view.dir, view.hostTheme), "utf8")
    const template = fs.readFileSync(path.join(view.dir, view.template), "utf8")

    // The JS goes inside a <script>: nothing in it may end the element or open an HTML comment.
    // The escapes are only right inside strings and regular expressions, so it must still parse.
    const js = rawJs.replace(/<\/script/gi, (m) => "<\\/" + m.slice(2)).replace(/<!--/g, () => "\\x3C!--")
    try { new vm.Script(js) } catch (e) { throw new BuildError(`${view.name}: the escaped JS does not parse: ${e.message}`) }
    checkText(view, js, css + hostTheme)

    const html = assemble(view, template, [hostTheme, css, js])
    const notices = licences(view, roots)
    const sizes = {
      view: view.name,
      html: Buffer.byteLength(html), htmlGzip: gz(html),
      js: Buffer.byteLength(js), jsGzip: gz(js),
      css: Buffer.byteLength(css), cssGzip: gz(css),
      packages: notices.packages.length,
      sourceFiles: files.length,
      useClientWarnings,
    }
    const map = sourcemap ? JSON.parse(fs.readFileSync(path.join(out, "surface.js.map"), "utf8")) : null
    return { html, licencesText: notices.text, sizes, perPackage: map ? breakdown(map, rawJs) : null }
  } finally {
    fs.rmSync(out, { recursive: true, force: true })
  }
}

function measuredWarning(view, sizes) {
  const file = path.join(view.dir, "measured.json")
  if (!fs.existsSync(file)) return null
  const measured = JSON.parse(fs.readFileSync(file, "utf8"))
  if (sizes.js <= measured.jsBytes * 1.1) return null
  return `${view.name}: the JS is ${sizes.js} bytes, more than 10% over the ${measured.jsBytes} bytes measured on ${measured.measured} (${measured.of}); measure the start-up again (design §11.1)`
}

function summary(view, sizes, warning) {
  const file = process.env.GITHUB_STEP_SUMMARY
  if (!file) return
  const rows = [
    `### ${view.name}: generated document`,
    "",
    "| | raw (bytes) | gzip -9 (bytes) |",
    "|---|---:|---:|",
    `| document | ${sizes.html} | ${sizes.htmlGzip} |`,
    `| JS | ${sizes.js} | ${sizes.jsGzip} |`,
    `| CSS | ${sizes.css} | ${sizes.cssGzip} |`,
    "",
    `${sizes.packages} npm packages, ${sizes.sourceFiles} source files.`,
  ]
  if (warning) rows.push("", `> **Warning:** ${warning}`)
  fs.appendFileSync(file, rows.join("\n") + "\n\n")
}

let failed = false
for (const view of VIEWS) {
  let result
  try {
    result = await buildView(view)
  } catch (e) {
    console.error(e instanceof BuildError ? e.message : `${view.name}: the build failed: ${e?.stack || e}`)
    process.exit(1)
  }
  const { html, licencesText, sizes, perPackage } = result
  const outputs = [[`${view.name}.html`, html], [`${view.name}.licenses.txt`, licencesText]]
  if (check) {
    const differs = outputs.some(([name, text]) => {
      const file = path.join(builtDir, name)
      return !fs.existsSync(file) || !fs.readFileSync(file).equals(Buffer.from(text))
    })
    if (differs) {
      console.error(`${view.name}: the generated files differ from their sources. Run \`make views\` and commit ${BUILT_REL}/.`)
      failed = true
    }
  } else {
    try {
      fs.mkdirSync(builtDir, { recursive: true })
      for (const [name, text] of outputs) fs.writeFileSync(path.join(builtDir, name), text)
    } catch (e) {
      console.error(`${view.name}: could not write ${BUILT_REL}/: ${e.message}`)
      process.exit(1)
    }
  }
  console.log(JSON.stringify(sizes))
  if (perPackage) console.log(perPackage)
  const warning = measuredWarning(view, sizes)
  if (warning) console.error(`warning: ${warning}`)
  summary(view, sizes, warning)
}
process.exit(failed ? 1 : 0)
