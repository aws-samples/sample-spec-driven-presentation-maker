// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * SdpmOrg deploys an organisation pack into org/ of the resource bucket: the content first
 * (prune, version.json excluded), then the build's version.json as the marker. The build
 * runs only when the stack is bundled, and SdpmData's template does not change with
 * SdpmOrg. Where the pack is comes from org.dir or SDPM_ORG_PACK (resolveOrgPackPath).
 *
 * The stack tests use a fake build that records its calls; the buildOrgPack tests run it
 * in a child node against a fake uv. The real uv never runs here.
 */

import { test } from "node:test";
import * as assert from "node:assert/strict";
import { spawnSync } from "child_process";
import * as fs from "fs";
import * as os from "os";
import * as path from "path";
import * as cdk from "aws-cdk-lib";
import * as s3 from "aws-cdk-lib/aws-s3";
import { Template } from "aws-cdk-lib/assertions";
import { DataStack } from "../lib/data-stack";
import { RuntimeStack } from "../lib/runtime-stack";
import { OrgStack } from "../lib/org-stack";
import { BuildOrgPack, resolveOrgPackPath } from "../lib/org-pack-build";

const ENV = { account: "111122223333", region: "ap-northeast-1" };
const VERSION_JSON = '{\n  "format": 1,\n  "name": "Acme",\n  "version": "2026.12.1",\n  "digest": "sha256:0"\n}\n';

const scratch = fs.mkdtempSync(path.join(os.tmpdir(), "sdpm-org-stack-"));
const PACK_DIR = path.join(scratch, "acme-pack");
const PACK_ZIP = path.join(scratch, "acme-pack.zip");
fs.mkdirSync(PACK_DIR);
fs.writeFileSync(PACK_ZIP, "PK");

interface Calls { calls: [string, string][] }

/** A build that writes a small built pack and its version.json. */
function fakeBuild(record: Calls, options: { writeMarker?: boolean } = {}): BuildOrgPack {
  return (src, out) => {
    record.calls.push([src, out]);
    fs.mkdirSync(path.join(out, "styles"), { recursive: true });
    fs.writeFileSync(path.join(out, "pack.yaml"), "format: 1\nname: Acme\nversion: 2026.12.1\n");
    fs.writeFileSync(path.join(out, "styles", "acme.html"), "<html></html>");
    if (options.writeMarker !== false) {
      fs.writeFileSync(path.join(out, "version.json"), VERSION_JSON);
    }
  };
}

function orgApp(options: { bundling?: string[]; packPath?: string; build?: BuildOrgPack } = {}) {
  const context = options.bundling === undefined ? {} : { "aws:cdk:bundling-stacks": options.bundling };
  const app = new cdk.App({ context });
  const data = new cdk.Stack(app, "SdpmData", { env: ENV });
  const bucket = new s3.Bucket(data, "ResourceBucket");
  const org = new OrgStack(app, "SdpmOrg", {
    env: ENV,
    resourceBucket: bucket,
    packPath: options.packPath ?? PACK_DIR,
    build: options.build ?? fakeBuild({ calls: [] }),
  });
  return { app, org };
}

function deployments(template: Template) {
  const found = template.findResources("Custom::CDKBucketDeployment");
  const byId = (prefix: string) => {
    const ids = Object.keys(found).filter((id) => id.startsWith(prefix) && !id.startsWith(`${prefix}Marker`));
    assert.equal(ids.length, 1, `one deployment ${prefix}: ${Object.keys(found).join(", ")}`);
    return { id: ids[0], resource: found[ids[0]] };
  };
  return { content: byId("DeployOrgPack"), marker: byId("DeployOrgPackMarker"), all: found };
}

// --- the deployments -------------------------------------------------------------------

test("the content syncs into org/ with prune and leaves version.json to the marker", () => {
  const { org } = orgApp({ bundling: ["SdpmOrg"] });
  const { content } = deployments(Template.fromStack(org));
  assert.equal(content.resource.Properties.DestinationBucketKeyPrefix, "org/");
  assert.equal(content.resource.Properties.Prune, true);
  assert.deepEqual(content.resource.Properties.Exclude, ["version.json"]);
});

test("the marker is the build's version.json, written into org/ after the content", () => {
  const { app, org } = orgApp({ bundling: ["SdpmOrg"] });
  const { content, marker } = deployments(Template.fromStack(org));
  assert.equal(marker.resource.Properties.DestinationBucketKeyPrefix, "org/");
  assert.equal(marker.resource.Properties.Prune, false);
  assert.ok((marker.resource.DependsOn as string[]).includes(content.id), "the marker waits for the content");

  const keys = marker.resource.Properties.SourceObjectKeys as string[];
  assert.equal(keys.length, 1);
  const hash = keys[0].replace(/\.zip$/, "");
  const staged = path.join(app.outdir, `asset.${hash}`, "version.json");
  assert.equal(fs.readFileSync(staged, "utf-8"), VERSION_JSON);
});

test("both deployments share one handler with 1024 MB and 2 GiB of /tmp", () => {
  const { org } = orgApp({ bundling: ["SdpmOrg"] });
  const template = Template.fromStack(org);
  const handlers = Object.values(template.findResources("AWS::Lambda::Function"));
  assert.equal(handlers.length, 1);
  assert.equal(handlers[0].Properties.MemorySize, 1024);
  assert.deepEqual(handlers[0].Properties.EphemeralStorage, { Size: 2048 });
});

test("deleting the stack leaves org/ in the bucket (retainOnDelete stays at its default)", () => {
  const { org } = orgApp({ bundling: ["SdpmOrg"] });
  const { content, marker } = deployments(Template.fromStack(org));
  for (const deployment of [content, marker]) {
    assert.equal(deployment.resource.Properties.RetainOnDelete, undefined);
  }
});

// --- when the build runs -----------------------------------------------------------------

test("the selected stack builds the pack once, from the pack's own path", () => {
  const record: Calls = { calls: [] };
  orgApp({ bundling: ["SdpmOrg"], build: fakeBuild(record) });
  assert.equal(record.calls.length, 1);
  assert.equal(record.calls[0][0], PACK_DIR);
});

test("a .zip pack synthesises and its path goes to the build", () => {
  const record: Calls = { calls: [] };
  orgApp({ bundling: ["SdpmOrg"], packPath: PACK_ZIP, build: fakeBuild(record) });
  assert.deepEqual(record.calls.map(([src]) => src), [PACK_ZIP]);
});

test("a synth that does not select SdpmOrg does not build the pack, even a .zip", () => {
  for (const bundling of [[], ["SdpmRuntime"]]) {
    const record: Calls = { calls: [] };
    const { org } = orgApp({ bundling, packPath: PACK_ZIP, build: fakeBuild(record) });
    Template.fromStack(org);
    assert.equal(record.calls.length, 0, `bundling-stacks ${JSON.stringify(bundling)}`);
  }
});

test("a CDK command that bundles every stack (cdk synth, cdk deploy --all) builds the pack", () => {
  for (const bundling of [["**"], undefined]) {
    const record: Calls = { calls: [] };
    orgApp({ bundling, build: fakeBuild(record) });
    assert.equal(record.calls.length, 1, `bundling-stacks ${JSON.stringify(bundling)}`);
  }
});

test("a build that fails stops synth", () => {
  const failing: BuildOrgPack = () => {
    throw new Error("problem: pack.yaml: name is missing");
  };
  assert.throws(() => orgApp({ bundling: ["SdpmOrg"], build: failing }), /name is missing/);
});

test("a build that writes no version.json stops synth", () => {
  const record: Calls = { calls: [] };
  assert.throws(
    () => orgApp({ bundling: ["SdpmOrg"], build: fakeBuild(record, { writeMarker: false }) }),
    /did not write version\.json/,
  );
});

// --- SdpmData stays the same -------------------------------------------------------------

function dataTemplate(withOrg: boolean): Record<string, unknown> {
  const app = new cdk.App({ context: { "aws:cdk:bundling-stacks": [] } });
  const data = new DataStack(app, "SdpmData", { env: ENV, enableInvocationLogging: false, enableTransactionSearch: false });
  new RuntimeStack(app, "SdpmRuntime", {
    env: ENV,
    table: data.table,
    pptxBucket: data.pptxBucket,
    resourceBucket: data.resourceBucket,
    allowedClients: [],
    useAuthStack: true,
  });
  if (withOrg) {
    new OrgStack(app, "SdpmOrg", {
      env: ENV,
      resourceBucket: data.resourceBucket,
      packPath: PACK_DIR,
      build: fakeBuild({ calls: [] }),
    });
  }
  return Template.fromStack(data).toJSON();
}

test("SdpmData's template is the same with and without SdpmOrg", () => {
  const without = dataTemplate(false);
  const withOrg = dataTemplate(true);
  assert.deepEqual(withOrg, without);
  // No BucketDeployment ownership tag on the resource bucket.
  assert.ok(!JSON.stringify(withOrg).includes("aws-cdk:cr-owned:org/"));
});

// --- where the pack is -------------------------------------------------------------------

test("no org.dir and no SDPM_ORG_PACK: no pack, so no SdpmOrg", () => {
  assert.equal(resolveOrgPackPath(undefined, {}, scratch), undefined);
  assert.equal(resolveOrgPackPath(null, {}, scratch), undefined);
  assert.equal(resolveOrgPackPath("", {}, scratch), undefined);
});

test("org.dir is read from the repository root, absolute, or under ~", () => {
  assert.equal(resolveOrgPackPath("acme-pack", {}, scratch), PACK_DIR);
  assert.equal(resolveOrgPackPath("./acme-pack.zip", {}, scratch), PACK_ZIP);
  assert.equal(resolveOrgPackPath(PACK_DIR, {}, "/nowhere"), PACK_DIR);
  const home = os.homedir();
  const underHome = path.relative(home, PACK_DIR);
  if (!underHome.startsWith("..") && !path.isAbsolute(underHome)) {
    assert.equal(resolveOrgPackPath(`~/${underHome}`, {}, "/nowhere"), PACK_DIR);
  }
});

test("SDPM_ORG_PACK takes the place of org.dir, and an empty one means no pack", () => {
  assert.equal(resolveOrgPackPath("missing", { SDPM_ORG_PACK: "acme-pack.zip" }, scratch), PACK_ZIP);
  assert.equal(resolveOrgPackPath("acme-pack", { SDPM_ORG_PACK: "" }, scratch), undefined);
});

test("in CodeBuild only SDPM_ORG_PACK counts, from the repository root", () => {
  const codebuild = { CODEBUILD_BUILD_ID: "sdpm-deploy:1" };
  assert.equal(resolveOrgPackPath("acme-pack", codebuild, scratch), undefined);
  assert.equal(resolveOrgPackPath("acme-pack", { ...codebuild, SDPM_ORG_PACK: "" }, scratch), undefined);
  assert.equal(resolveOrgPackPath(undefined, { ...codebuild, SDPM_ORG_PACK: "acme-pack" }, scratch), PACK_DIR);
});

test("a pack path that is not a folder or a .zip stops synth", () => {
  const notZip = path.join(scratch, "pack.tar");
  fs.writeFileSync(notZip, "");
  assert.throws(() => resolveOrgPackPath("missing", {}, scratch), /Config error: org\.dir ".*missing" is not a folder or a \.zip file\./);
  assert.throws(() => resolveOrgPackPath("pack.tar", {}, scratch), /is not a folder or a \.zip file/);
  assert.throws(() => resolveOrgPackPath(undefined, { SDPM_ORG_PACK: "missing" }, scratch), /Config error: SDPM_ORG_PACK/);
  assert.throws(() => resolveOrgPackPath(42, {}, scratch), /org\.dir must be the path/);
});

// --- the uv build: where its output goes ---------------------------------------------------

const POSIX = process.platform !== "win32";
const BUILD_MODULE = path.resolve(__dirname, "../lib/org-pack-build");

/**
 * Calls buildOrgPack in a child node, with a fake `uv` first on PATH (or no uv at all),
 * and returns the child's exit status and its own stderr.
 */
function runBuild(fakeUv: string | undefined) {
  const bin = fs.mkdtempSync(path.join(scratch, "bin-"));
  if (fakeUv !== undefined) {
    fs.writeFileSync(path.join(bin, "uv"), `#!/bin/sh\nPATH=/usr/bin:/bin\n${fakeUv}\n`, { mode: 0o755 });
  }
  const code = `require(${JSON.stringify(BUILD_MODULE)}).buildOrgPack("acme-pack", "out")`;
  return spawnSync(process.execPath, ["--require", "ts-node/register", "-e", code], {
    cwd: path.resolve(__dirname, ".."),
    env: { ...process.env, PATH: bin, TS_NODE_TRANSPILE_ONLY: "1" },
    encoding: "utf-8",
    maxBuffer: 64 * 1024 * 1024,
  });
}

test("a build that passes shows its notices and its summary to the deployer", { skip: !POSIX }, () => {
  const result = runBuild('echo "notice: styles/acme.html: same name as a built-in" >&2\necho "Acme v1: 1 styles"');
  assert.equal(result.status, 0, result.stderr);
  assert.match(result.stderr, /notice: styles\/acme\.html: same name as a built-in/);
  assert.match(result.stderr, /Acme v1: 1 styles/);
});

test("a build with more than 1 MB of notices still passes", { skip: !POSIX }, () => {
  const result = runBuild('yes "notice: styles/acme.html: same name as a built-in" | head -c 2000000 >&2\necho done');
  assert.equal(result.status, 0, result.stderr.slice(-2000));
  assert.ok(result.stderr.length > 2000000);
});

test("a build that fails shows its problems and stops with the exit code", { skip: !POSIX }, () => {
  const result = runBuild('echo "problem: pack.yaml: name is missing" >&2\nexit 1');
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /problem: pack\.yaml: name is missing/);
  assert.match(result.stderr, /The organisation pack acme-pack did not pass its checks \(exit 1\)/);
});

test("without uv the build stops and says uv is required", { skip: !POSIX }, () => {
  const result = runBuild(undefined);
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /uv is required to build the organisation pack/);
});
