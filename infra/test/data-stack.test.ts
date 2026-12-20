// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
/**
 * The bundled asset catalogs deploy one per source into assets/<source>/, so a
 * deployment's prune never reaches the sources an organization uploads to
 * assets/<other>/. Asset bundling is skipped.
 */

import { test } from "node:test";
import * as assert from "node:assert/strict";
import * as cdk from "aws-cdk-lib";
import { Template } from "aws-cdk-lib/assertions";
import { DataStack } from "../lib/data-stack";

function deploymentPrefixes(): string[] {
  const app = new cdk.App({ context: { "aws:cdk:bundling-stacks": [] } });
  const data = new DataStack(app, "SdpmData", {
    env: { account: "111122223333", region: "ap-northeast-1" },
    enableInvocationLogging: false,
    enableTransactionSearch: false,
  });
  const deployments = Template.fromStack(data).findResources("Custom::CDKBucketDeployment");
  return Object.values(deployments).map((r) => r.Properties.DestinationBucketKeyPrefix as string);
}

test("each bundled asset catalog deploys into its own assets/<source>/ prefix", () => {
  const prefixes = deploymentPrefixes();
  const assetPrefixes = prefixes.filter((p) => p.startsWith("assets"));
  assert.deepEqual(assetPrefixes.sort(), ["assets/aws/", "assets/lucide/", "assets/material/"]);
});

test("no deployment targets the bare assets/ prefix", () => {
  const prefixes = deploymentPrefixes();
  for (const bare of ["assets", "assets/"]) {
    assert.ok(!prefixes.includes(bare), `a deployment targets ${bare}`);
  }
});

test("no SdpmData deployment writes to org/ (the organisation pack is SdpmOrg's)", () => {
  const prefixes = deploymentPrefixes();
  assert.ok(prefixes.length > 0);
  for (const prefix of prefixes) {
    assert.ok(!prefix.startsWith("org"), `a deployment targets ${prefix}`);
  }
});
