// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
// Security: This stack follows AWS security best practices for sample code.
// For production use, review and enhance IAM policies, encryption, and logging.
/**
 * Org Stack — deploys an organisation pack into org/ of the resource bucket.
 *
 * Synth checks and builds the pack (sdpm.knowledge.orgpack, through uv) only when this
 * stack is bundled: `cdk deploy SdpmOrg --exclusively`, or any CDK command that bundles
 * every stack (`cdk deploy --all`, `cdk synth`, `cdk diff`, `cdk deploy <stack>` without
 * --exclusively). scripts/deploy.sh puts this stack in the app only for
 * `--stack "SdpmOrg --exclusively"`.
 *
 * The content is synced first (prune on, version.json excluded), then org/version.json is
 * written: readers re-read the pack when that marker changes, so they see it only after the
 * content is in place. Deleting the stack leaves org/ in the bucket (retainOnDelete stays at
 * its default); retiring a pack is a documented procedure.
 */

import * as cdk from "aws-cdk-lib";
import * as s3 from "aws-cdk-lib/aws-s3";
import * as s3assets from "aws-cdk-lib/aws-s3-assets";
import * as s3deploy from "aws-cdk-lib/aws-s3-deployment";
import { Construct } from "constructs";
import * as fs from "fs";
import * as path from "path";
import { BuildOrgPack, buildOrgPack } from "./org-pack-build";

/** The asset input: an empty folder. The pack's location goes to the build only. */
export const ORG_PACK_INPUT_DIR = path.join(__dirname, "org-pack-input");

/** The resource bucket prefix the pack deploys to. */
export const ORG_PREFIX = "org/";

export interface OrgStackProps extends cdk.StackProps {
  /** SdpmData's resource bucket. Only its name and ARN are used. */
  resourceBucket: s3.IBucket;
  /** Absolute path of the pack folder or .zip (resolveOrgPackPath). */
  packPath: string;
  /** The build; tests pass a fake. Default: buildOrgPack (uv). */
  build?: BuildOrgPack;
}

export class OrgStack extends cdk.Stack {
  constructor(scope: Construct, id: string, props: OrgStackProps) {
    super(scope, id, props);
    const build = props.build ?? buildOrgPack;
    const packPath = props.packPath;

    // BucketDeployment tags its destination bucket (aws-cdk:cr-owned:<prefix>:<id>). Given
    // SdpmData's bucket itself, that tag would land in SdpmData's template, which would then
    // change with SdpmOrg. An imported reference has nothing to tag, so SdpmData's template
    // stays the same. Name and ARN come from SdpmData's exports SdpmRuntime already uses.
    const bucket = s3.Bucket.fromBucketAttributes(this, "ResourceBucket", {
      bucketName: props.resourceBucket.bucketName,
      bucketArn: props.resourceBucket.bucketArn,
    });

    // CDK's bundling requires a folder input and checks that before it decides to skip an
    // unselected stack. Local bundling does not read its input, so the input is an empty
    // folder in this repository and the pack (folder or .zip) goes to the build only. CDK
    // also never walks the pack folder (.git and the like).
    let markerJson: string | undefined; // the build's version.json, when bundling ran
    const asset = new s3assets.Asset(this, "OrgPackAsset", {
      path: ORG_PACK_INPUT_DIR,
      assetHashType: cdk.AssetHashType.OUTPUT,
      bundling: {
        // CDK requires an image; local bundling returns true or throws, so Docker never runs.
        // The same image DataStack names, so no new image comes in.
        image: cdk.DockerImage.fromRegistry("python:3.13-slim"),
        local: {
          tryBundle(outputDir: string): boolean {
            build(packPath, outputDir);
            const written = path.join(outputDir, "version.json");
            if (!fs.existsSync(written)) {
              throw new Error("the organisation pack build did not write version.json");
            }
            markerJson = fs.readFileSync(written, "utf-8");
            return true;
          },
        },
      },
    });
    // A cached staging would skip tryBundle; never deploy the "{}" placeholder then.
    if (this.bundlingRequired && markerJson === undefined) {
      throw new Error("the organisation pack build did not write version.json");
    }

    // The handler downloads the asset zip (a pack unpacks to at most 500 MB) to /tmp and
    // unpacks all of it: zip + content + headroom = 2 GiB. Change this with the pack limits in
    // sdpm.knowledge.orgpack.limits. Both deployments use the same values, so they share one
    // singleton handler (its id comes from memoryLimit and ephemeralStorageSize).
    const handler = { memoryLimit: 1024, ephemeralStorageSize: cdk.Size.gibibytes(2) };
    const content = new s3deploy.BucketDeployment(this, "DeployOrgPack", {
      sources: [s3deploy.Source.bucket(asset.bucket, asset.s3ObjectKey)],
      destinationBucket: bucket,
      destinationKeyPrefix: ORG_PREFIX,
      exclude: ["version.json"],
      prune: true,
      ...handler,
    });
    // The marker is the build's version.json as a small data asset, so this deployment does
    // not download the pack. When bundling is skipped (this stack is not selected) it is not
    // deployed, so its content is an unused "{}".
    const marker = new s3deploy.BucketDeployment(this, "DeployOrgPackMarker", {
      sources: [s3deploy.Source.data("version.json", markerJson ?? "{}")],
      destinationBucket: bucket,
      destinationKeyPrefix: ORG_PREFIX,
      prune: false,
      ...handler,
    });
    marker.node.addDependency(content);
  }
}
