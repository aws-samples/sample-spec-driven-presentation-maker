// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * AuthStack owns the WebClient, including its callback/logout URLs. WebUiStack
 * publishes its CloudFront site URL in SSM and calls AuthStack's WebClientUrls
 * function (infra/lambdas/cognito-callback-urls,
 * tests/test_cognito_callback_urls.py) when the URL is created or changes.
 * Asset bundling skipped.
 */

import { test } from "node:test";
import * as assert from "node:assert/strict";
import * as fs from "node:fs";
import * as path from "node:path";
import * as cdk from "aws-cdk-lib";
import { Template } from "aws-cdk-lib/assertions";
import { DataStack } from "../lib/data-stack";
import { WebUiStack, outerPagePolicy } from "../lib/web-ui-stack";

function synthWebUi(): Template {
  const app = new cdk.App({ context: { "aws:cdk:bundling-stacks": [] } });
  const env = { account: "111122223333", region: "ap-northeast-1" };
  const data = new DataStack(app, "SdpmData", { env, enableInvocationLogging: false, enableTransactionSearch: false });
  const webUi = new WebUiStack(app, "SdpmWebUi", {
    env,
    table: data.table,
    pptxBucket: data.pptxBucket,
    resourceBucket: data.resourceBucket,
    agentRuntimeArn: "arn:aws:bedrock-agentcore:ap-northeast-1:111122223333:runtime/sdpm_agent-test",
    defaultChatModelId: "model-chat",
    defaultCreateModelId: "model-create",
    allowedModels: [],
  });
  return Template.fromStack(webUi);
}

const t = synthWebUi();

test("the site URL is published for AuthStack and AuthStack's function is called with it", () => {
  // The CloudFront URL reaches the WebClient only through AuthStack's
  // WebClientUrls function (service token from SSM), which reads this parameter.
  const params = Object.values(t.findResources("AWS::SSM::Parameter"))
    .filter((p) => p.Properties.Name === "/sdpm/web-ui/site-url");
  assert.equal(params.length, 1);
  const [scheme, domain] = params[0].Properties.Value["Fn::Join"][1];
  assert.equal(scheme, "https://");
  assert.match(domain["Fn::GetAtt"][0], /^Distribution/);
  assert.equal(domain["Fn::GetAtt"][1], "DomainName");

  const resources = Object.entries(t.findResources("Custom::WebClientUrls"));
  assert.equal(resources.length, 1);
  const [, res] = resources[0];
  assert.deepEqual(Object.keys(res.Properties).sort(), ["ServiceToken", "SiteUrl"]);
  assert.deepEqual(res.Properties.SiteUrl, params[0].Properties.Value);
  const tokenParam = res.Properties.ServiceToken.Ref;
  assert.equal(t.toJSON().Parameters[tokenParam].Default, "/sdpm/auth/web-client-urls-fn-arn");
  // Runs after the parameter holds the new URL.
  const [paramId] = Object.entries(t.findResources("AWS::SSM::Parameter"))
    .find(([, p]) => p.Properties.Name === "/sdpm/web-ui/site-url")!;
  assert.ok([res.DependsOn].flat().includes(paramId));
});

test("no other writer of the WebClient URLs is left in this stack", () => {
  assert.deepEqual(t.findResources("Custom::CognitoCallbackUrls"), {});
});

test("no custom resource calls UpdateUserPoolClient with a fixed payload", () => {
  // An AwsCustomResource sends exactly the parameters it was given, and
  // UpdateUserPoolClient resets the rest (this dropped sdpm-mcp/invoke).
  for (const [id, res] of Object.entries(t.findResources("Custom::AWS"))) {
    const calls = JSON.stringify([res.Properties.Create, res.Properties.Update]);
    assert.doesNotMatch(calls, /updateUserPoolClient/i, id);
  }
});

test("this stack cannot change the WebClient", () => {
  const actions = Object.values(t.findResources("AWS::IAM::Policy"))
    .flatMap((p) => p.Properties.PolicyDocument.Statement as Array<{ Action: string | string[] }>)
    .flatMap((s) => [s.Action].flat());
  assert.ok(!actions.some((a) => /^cognito-idp:(UpdateUserPoolClient|\*)$/.test(a)), JSON.stringify(actions));
});

test("pptx/* forwards response-content-disposition; previews/* and decks/*/* keep the preview policy", () => {
  // api/index.py signs response-content-disposition into the PPTX URL so S3 names the
  // download after the deck; only a cache policy's query strings reach the origin.
  const policies = t.findResources("AWS::CloudFront::CachePolicy");
  const idOf = (name: string) => {
    const found = Object.entries(policies).filter(([, p]) => p.Properties.CachePolicyConfig.Name === name);
    assert.equal(found.length, 1, name);
    return found[0];
  };
  const [pptxId, pptx] = idOf("sdpm-pptx-cache");
  const [previewId, preview] = idOf("sdpm-preview-cache");
  const qs = (p: typeof pptx) => p.Properties.CachePolicyConfig.ParametersInCacheKeyAndForwardedToOrigin.QueryStringsConfig;
  assert.deepEqual(qs(pptx), { QueryStringBehavior: "whitelist", QueryStrings: ["_t", "response-content-disposition"] });
  assert.deepEqual(qs(preview), { QueryStringBehavior: "whitelist", QueryStrings: ["_t"] });

  const [dist] = Object.values(t.findResources("AWS::CloudFront::Distribution"));
  const behaviours = dist.Properties.DistributionConfig.CacheBehaviors as Array<{ PathPattern: string; CachePolicyId: { Ref: string }; TrustedKeyGroups: unknown[] }>;
  const policyOf = (pattern: string) => behaviours.find((b) => b.PathPattern === pattern)!.CachePolicyId.Ref;
  assert.equal(policyOf("pptx/*"), pptxId);
  assert.equal(policyOf("previews/*"), previewId);
  assert.equal(policyOf("decks/*/*"), previewId);
  // Still signed URLs only.
  assert.equal(behaviours.find((b) => b.PathPattern === "pptx/*")!.TrustedKeyGroups.length, 1);
});

test("Web UI pages carry the shared outer-page policy: frame-src is the deck bucket's regional host", () => {
  // A framed deck or block can navigate its own frame; only frame-src on the page stops
  // it (docs/en/architecture.md, HTML Deck Security). Decks, blocks and thumbnails are
  // presigned on the bucket's regional host (api/html_presign.py).
  const policies = Object.entries(t.findResources("AWS::CloudFront::ResponseHeadersPolicy"));
  assert.equal(policies.length, 1);
  const [policyId, policy] = policies[0];
  const csp = policy.Properties.ResponseHeadersPolicyConfig.SecurityHeadersConfig.ContentSecurityPolicy;
  assert.equal(csp.Override, true);
  const rendered = JSON.stringify(csp.ContentSecurityPolicy);
  assert.match(rendered, /^\{"Fn::Join":\["",\["frame-src https:\/\/",\{"Fn::Sub":\["\$\{Bucket\}\.s3\.\$\{AWS::Region\}\.amazonaws\.com"/);
  assert.match(rendered, /PptxBucket/);
  assert.doesNotMatch(rendered, /\*|data:|http:/);

  const [dist] = Object.values(t.findResources("AWS::CloudFront::Distribution"));
  const config = dist.Properties.DistributionConfig;
  assert.deepEqual(config.DefaultCacheBehavior.ResponseHeadersPolicyId, { Ref: policyId });
  // Previews and PPTX downloads are not pages: they keep their behaviours as they were.
  for (const b of config.CacheBehaviors as Array<{ ResponseHeadersPolicyId?: unknown }>) {
    assert.equal(b.ResponseHeadersPolicyId, undefined);
  }
});

test("outerPagePolicy renders the web-ui entry of outer_page_csp.json", () => {
  assert.equal(outerPagePolicy("web-ui", { decks: "https://b.s3.r.amazonaws.com" }), "frame-src https://b.s3.r.amazonaws.com");
  assert.throws(() => outerPagePolicy("web-ui", {}), /no value for \{decks\}/);
});

test("Web UI pages carry the load policy as Content-Security-Policy-Report-Only, sized to what they call", () => {
  // Reported, not blocked: a follow-up enforces it once the dev console shows no reports.
  const [, policy] = Object.entries(t.findResources("AWS::CloudFront::ResponseHeadersPolicy"))[0];
  const headers = policy.Properties.ResponseHeadersPolicyConfig.CustomHeadersConfig.Items as Array<{ Header: string; Override: boolean; Value: unknown }>;
  assert.deepEqual(headers.map((h) => [h.Header, h.Override]), [["Content-Security-Policy-Report-Only", true]]);
  const value = JSON.stringify(headers[0].Value);
  const directives = new Map(
    outerPagePolicy("web-ui-report-only", { decks: "DECKS", backends: "BACKENDS" }).split("; ").map((d) => [d.split(" ")[0], d] as const),
  );
  assert.deepEqual([...directives.keys()], [
    "default-src", "script-src", "style-src", "img-src", "font-src", "connect-src", "frame-src", "object-src", "base-uri",
  ]);
  assert.equal(directives.get("default-src"), "default-src 'self'");
  assert.equal(directives.get("object-src"), "object-src 'none'");
  assert.equal(directives.get("base-uri"), "base-uri 'none'");
  assert.equal(directives.get("img-src"), "img-src 'self' data: blob: DECKS");
  assert.equal(directives.get("connect-src"), "connect-src 'self' BACKENDS");
  for (const d of ["default-src 'self'", "script-src 'self' 'unsafe-inline'", "font-src 'self'", "object-src 'none'; base-uri 'none'"]) {
    assert.ok(value.includes(d), d);
  }
  // {decks}: the deck bucket's regional host, as in the enforced frame-src.
  assert.match(value, /img-src 'self' data: blob: https:\/\/",\{"Fn::Sub":\["\$\{Bucket\}\.s3\.\$\{AWS::Region\}\.amazonaws\.com"/);
  // {backends}: the REST API (this stack's HTTP API), Cognito, AgentCore and the bucket's global host.
  const api = Object.keys(t.findResources("AWS::ApiGatewayV2::Api"));
  assert.equal(api.length, 1);
  assert.ok(value.includes(`connect-src 'self' ",{"Fn::Join":[" ",[{"Fn::GetAtt":["${api[0]}","ApiEndpoint"]}`), value);
  for (const host of [
    "https://cognito-idp.ap-northeast-1.amazonaws.com",
    ".auth.ap-northeast-1.amazoncognito.com",
    "https://bedrock-agentcore.ap-northeast-1.amazonaws.com",
    "wss://bedrock-agentcore.ap-northeast-1.amazonaws.com",
    ".s3.amazonaws.com",
  ]) assert.ok(value.includes(host), host);
  const prefixParam = Object.values(t.toJSON().Parameters as Record<string, { Default?: string }>)
    .find((p) => p.Default === "/sdpm/auth/cognito-domain-prefix");
  assert.ok(prefixParam, "Cognito domain prefix read from SSM");
  assert.doesNotMatch(value, /\*|http:|'unsafe-eval'/);
});

/** The Web UI's pages as the static export serves them (each `page.tsx` under `web-ui/src/app`, route groups dropped). */
function webUiPages(): string[] {
  const pages: string[] = [];
  const walk = (dir: string, route: string[]) => {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      if (entry.isDirectory()) {
        if (entry.name === "api") continue; // local-only API routes, not in the static export
        walk(path.join(dir, entry.name), /^\(.*\)$/.test(entry.name) ? route : [...route, entry.name]);
      } else if (entry.name === "page.tsx") {
        pages.push(route.length ? `/${route.join("/")}/` : "/");
      }
    }
  };
  walk(path.join(__dirname, "..", "..", "web-ui", "src", "app"), []);
  return pages.sort();
}

/** Whether a CloudFront path pattern matches a request path (`*`: any characters, `?`: one). */
function cloudFrontMatches(pattern: string, uri: string): boolean {
  const body = pattern.replace(/^\/?/, "/").replace(/[.+^${}()|[\]\\]/g, "\\$&").replace(/\*/g, ".*").replace(/\?/g, ".");
  return new RegExp(`^${body}$`).test(uri);
}

test("no Web UI page falls under a cache behaviour: every page is served by the site bucket", () => {
  // A behaviour other than the default sends the request to the deck bucket with signed URLs
  // only, so a page under one answers 403 (MissingKey). CloudFront picks the behaviour from the
  // viewer's path, before UrlRewrite adds index.html.
  assert.ok(cloudFrontMatches("decks/*/*", "/decks/a/") && !cloudFrontMatches("decks/*/*", "/decks/"));
  const pages = webUiPages();
  const [dist] = Object.values(t.findResources("AWS::CloudFront::Distribution"));
  const patterns = (dist.Properties.DistributionConfig.CacheBehaviors as Array<{ PathPattern: string }>).map((b) => b.PathPattern);
  for (const page of pages) {
    const uris = page === "/" ? ["/", "/index.html", "/index.txt"] : [page, page.slice(0, -1), `${page}index.html`, `${page}index.txt`];
    for (const uri of uris) {
      const hit = patterns.find((pattern) => cloudFrontMatches(pattern, uri));
      assert.equal(hit, undefined, `${uri} falls under the ${hit} behaviour`);
    }
  }
  // The walk found the pages (Present included), so the check above covered them.
  assert.ok(pages.includes("/decks/") && pages.includes("/present/"), pages.join(" "));
});
