// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
// Security: This stack follows AWS security best practices for sample code.
// For production use, review and enhance IAM policies, encryption, and logging.
/**
 * Data Stack — Amazon DynamoDB table, S3 buckets, and default resource deployment.
 *
 * Creates the shared data layer used by all other stacks.
 */

import * as cdk from "aws-cdk-lib";
import * as dynamodb from "aws-cdk-lib/aws-dynamodb";
import * as iam from "aws-cdk-lib/aws-iam";
import * as lambda from "aws-cdk-lib/aws-lambda";
import * as logs from "aws-cdk-lib/aws-logs";
import * as s3 from "aws-cdk-lib/aws-s3";
import * as s3deploy from "aws-cdk-lib/aws-s3-deployment";
import * as ssm from "aws-cdk-lib/aws-ssm";
import { Construct } from "constructs";
import * as path from "path";

interface DataStackProps extends cdk.StackProps {
  /** Enable Bedrock Model Invocation Logging. Opt-in, default false. */
  enableInvocationLogging?: boolean;
  /**
   * Enable CloudWatch Transaction Search (X-Ray spans → `aws/spans` log group).
   * Required for per-user token queries via GenAI Observability span attributes.
   * Account-level setting — opt-in, default false. Skipped if already enabled.
   */
  enableTransactionSearch?: boolean;
}

export class DataStack extends cdk.Stack {
  /** Amazon DynamoDB table for decks, slides, and templates. */
  public readonly table: dynamodb.TableV2;
  /** S3 bucket for generated PPTX files and previews. */
  public readonly pptxBucket: s3.Bucket;
  /** S3 bucket for templates, assets, and reference documents. */
  public readonly resourceBucket: s3.Bucket;
  /** KB ID SSM parameter name (empty if KB not enabled). */
  public readonly kbSsmParamName: string;
  /** S3 Vector Bucket name (empty if KB not enabled). */
  public readonly vectorBucketName: string;
  /** S3 Vector Index name (empty if KB not enabled). */
  public readonly vectorIndexName: string;

  constructor(scope: Construct, id: string, props?: DataStackProps) {
    super(scope, id, props);

    // --- Amazon DynamoDB ---
    this.table = new dynamodb.TableV2(this, "DecksTable", {
      partitionKey: { name: "PK", type: dynamodb.AttributeType.STRING },
      sortKey: { name: "SK", type: dynamodb.AttributeType.STRING },
      billing: dynamodb.Billing.onDemand(),
      removalPolicy: cdk.RemovalPolicy.DESTROY,
      pointInTimeRecovery: true,
      encryption: dynamodb.TableEncryptionV2.awsManagedKey(),
      globalSecondaryIndexes: [
        {
          indexName: "PublicDecks",
          partitionKey: { name: "GSI1PK", type: dynamodb.AttributeType.STRING },
          sortKey: { name: "GSI1SK", type: dynamodb.AttributeType.STRING },
        },
      ],
    });

    // --- S3 Buckets ---
    this.pptxBucket = new s3.Bucket(this, "PptxBucket", {
      encryption: s3.BucketEncryption.S3_MANAGED,
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      enforceSSL: true,
      serverAccessLogsPrefix: "access-logs/",
      removalPolicy: cdk.RemovalPolicy.DESTROY,
      autoDeleteObjects: true,
      eventBridgeEnabled: true,
      cors: [
        {
          allowedMethods: [s3.HttpMethods.GET, s3.HttpMethods.PUT, s3.HttpMethods.HEAD],
          allowedOrigins: ["*"],
          allowedHeaders: ["*"],
          exposedHeaders: ["ETag"],
        },
      ],
      lifecycleRules: [
        {
          // Raw user attachment sources are temporary; committed import bundles
          // live under decks/. Prefix-only (no tag filter) so that objects from
          // older releases — which carry no sdpm-class tag — also expire, and
          // so the abort-multipart setting can live in the same rule (S3 forbids
          // combining it with tag filters).
          prefix: "uploads/",
          expiration: cdk.Duration.days(90),
          noncurrentVersionExpiration: cdk.Duration.days(7),
          abortIncompleteMultipartUploadAfter: cdk.Duration.days(1),
        },
        {
          // Rebuildable attachment conversion cache.
          prefix: "attachment-cache/v1/",
          expiration: cdk.Duration.days(7),
          noncurrentVersionExpiration: cdk.Duration.days(7),
        },
        {
          // Rebuildable template → HTML conversion cache (theme.css,
          // template.json, layout SVGs) for HTML decks; rebuilt on a miss.
          prefix: "template-html-cache/",
          expiration: cdk.Duration.days(30),
          noncurrentVersionExpiration: cdk.Duration.days(7),
        },
        {
          // Clean up old PPTX versions after 90 days
          prefix: "pptx/",
          expiration: cdk.Duration.days(90),
          noncurrentVersionExpiration: cdk.Duration.days(30),
        },
        {
          // Clean up version history after 30 days
          prefix: "history/",
          expiration: cdk.Duration.days(30),
        },
      ],
    });

    // Allow CloudFront OAC to read preview images (policy added here to avoid
    // cross-stack dependency cycle between DataStack and WebUiStack).
    this.pptxBucket.addToResourcePolicy(new iam.PolicyStatement({
      sid: "AllowCloudFrontOACPreview",
      effect: iam.Effect.ALLOW,
      principals: [new iam.ServicePrincipal("cloudfront.amazonaws.com")],
      actions: ["s3:GetObject"],
      resources: [
        `${this.pptxBucket.bucketArn}/previews/*`,
        `${this.pptxBucket.bucketArn}/decks/*`,
        `${this.pptxBucket.bucketArn}/pptx/*`,
      ],
      conditions: {
        StringEquals: { "aws:SourceAccount": this.account },
      },
    }));

    this.resourceBucket = new s3.Bucket(this, "ResourceBucket", {
      encryption: s3.BucketEncryption.S3_MANAGED,
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      enforceSSL: true,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
      autoDeleteObjects: true,
    });

    // --- Deploy default resources to S3 ---
    new s3deploy.BucketDeployment(this, "DeployReferences", {
      sources: [
        s3deploy.Source.asset(path.join(__dirname, "../../sdpm/references")),
      ],
      destinationBucket: this.resourceBucket,
      destinationKeyPrefix: "references/",
    });

    new s3deploy.BucketDeployment(this, "DeployAssets", {
      sources: [
        s3deploy.Source.asset(path.join(__dirname, "../../sdpm/templates")),
      ],
      destinationBucket: this.resourceBucket,
      destinationKeyPrefix: "templates/",
    });

    // Deploy the bundled asset catalogs — auto-download if not present.
    // One deployment per catalog, each into its own assets/<source>/ prefix: a
    // deployment prunes only under its prefix, so sources an organization uploads
    // to assets/<other>/ (scripts/upload_assets.py) survive every deploy. The files
    // at the root of sdpm/assets/ are local-only and are not deployed.
    // The asset root is sdpm/ (not sdpm/scripts): the download scripts import the
    // sdpm package, so the Docker fallback needs it inside the container too.
    const skillDir = path.join(__dirname, "../../sdpm");
    const assetsDir = path.join(skillDir, "assets");
    const scriptsDir = path.join(skillDir, "scripts");
    for (const source of ["aws", "material"]) {
      new s3deploy.BucketDeployment(this, `DeployIcons-${source}`, {
        sources: [
          s3deploy.Source.asset(skillDir, {
            exclude: ["assets/aws", "assets/material", "**/__pycache__", "**/.venv", "build", "dist"],
            bundling: {
              image: cdk.DockerImage.fromRegistry("python:3.13-slim"),
              command: [
                "bash", "-c",
                `python3 /asset-input/scripts/download_${source}_icons.py && ` +
                `cp -r /asset-input/assets/${source}/. /asset-output/`,
              ],
              local: {
                tryBundle(outputDir: string): boolean {
                  const fs = require("fs");
                  const { execSync } = require("child_process");
                  // Download when the catalog is missing or not sdpm-assets/2 (an older install).
                  const manifestPath = path.join(assetsDir, source, "manifest.json");
                  const current = (): boolean => {
                    try {
                      const manifest = JSON.parse(fs.readFileSync(manifestPath, "utf-8"));
                      return manifest !== null && typeof manifest === "object" && manifest.format === "sdpm-assets/2";
                    } catch {
                      return false;
                    }
                  };
                  if (!current()) {
                    execSync(`python3 ${path.join(scriptsDir, `download_${source}_icons.py`)}`, { stdio: "inherit" });
                  }
                  execSync(`cp -r ${path.join(assetsDir, source)}/. ${outputDir}/`, { stdio: "inherit" });
                  return true;
                },
              },
            },
          }),
        ],
        destinationBucket: this.resourceBucket,
        destinationKeyPrefix: `assets/${source}/`,
        memoryLimit: 1024,
      });
    }

    // --- Outputs ---
    new cdk.CfnOutput(this, "TableName", { value: this.table.tableName });
    new cdk.CfnOutput(this, "PptxBucketName", { value: this.pptxBucket.bucketName });
    new cdk.CfnOutput(this, "ResourceBucketName", { value: this.resourceBucket.bucketName });

    // Builtin templates: S3 is source of truth (BucketDeployment above).
    // DDB metadata is populated lazily by API Lambda on first access.

    // --- Invocation Logging (optional, gated by features.enableInvocationLogging) ---
    if (props?.enableInvocationLogging) {
      // CloudWatch Logs group for Amazon Bedrock model invocation logs
      const bedrockLogGroup = new logs.LogGroup(this, "BedrockInvocationLogs", {
        logGroupName: "/aws/bedrock/model-invocation-logs",
        retention: logs.RetentionDays.ONE_MONTH,
        removalPolicy: cdk.RemovalPolicy.DESTROY,
      });

      // IAM role for Amazon Bedrock to write to CloudWatch Logs
      const bedrockLoggingRole = new iam.Role(this, "BedrockLoggingRole", {
        assumedBy: new iam.ServicePrincipal("bedrock.amazonaws.com"),
        description: "Allows Bedrock to write model invocation logs",
      });
      bedrockLogGroup.grantWrite(bedrockLoggingRole);
      bedrockLoggingRole.addToPolicy(new iam.PolicyStatement({
        actions: [
          "logs:CreateLogGroup",
          "logs:CreateLogStream",
          "logs:DescribeLogGroups",
          "logs:DescribeLogStreams",
          "logs:PutLogEvents",
        ],
        resources: [
          bedrockLogGroup.logGroupArn,
          `${bedrockLogGroup.logGroupArn}:*`,
        ],
      }));
      this.pptxBucket.grantWrite(bedrockLoggingRole, "bedrock-logs/*");

      // S3 bucket policy required by Amazon Bedrock for model invocation logging
      this.pptxBucket.addToResourcePolicy(new iam.PolicyStatement({
        sid: "BedrockModelInvocationLogsWrite",
        effect: iam.Effect.ALLOW,
        principals: [new iam.ServicePrincipal("bedrock.amazonaws.com")],
        actions: ["s3:PutObject"],
        resources: [`${this.pptxBucket.bucketArn}/bedrock-logs/*`],
        conditions: {
          StringEquals: { "aws:SourceAccount": this.account },
          ArnLike: { "aws:SourceArn": `arn:aws:bedrock:${this.region}:${this.account}:*` },
        },
      }));

      // Custom Resource Lambda for Amazon Bedrock logging + Transaction Search
      const loggingFn = new lambda.Function(this, "BedrockLoggingFn", {
        runtime: lambda.Runtime.PYTHON_3_13,
        architecture: lambda.Architecture.ARM_64,
        handler: "index.handler",
        code: lambda.Code.fromAsset(path.join(__dirname, "..", "lambdas", "bedrock-logging")),
        timeout: cdk.Duration.minutes(2),
        logGroup: new logs.LogGroup(this, "BedrockLoggingFnLogs", {
          logGroupName: "/aws/lambda/sdpm-bedrock-logging",
          retention: logs.RetentionDays.ONE_WEEK,
          removalPolicy: cdk.RemovalPolicy.DESTROY,
        }),
      });

      loggingFn.addToRolePolicy(new iam.PolicyStatement({
        actions: [
          "bedrock:PutModelInvocationLoggingConfiguration",
          "bedrock:GetModelInvocationLoggingConfiguration",
          "bedrock:DeleteModelInvocationLoggingConfiguration",
        ],
        resources: ["*"],
      }));
      loggingFn.addToRolePolicy(new iam.PolicyStatement({
        actions: ["iam:PassRole"],
        resources: [bedrockLoggingRole.roleArn],
      }));

      new cdk.CustomResource(this, "BedrockLoggingConfig", {
        serviceToken: loggingFn.functionArn,
        properties: {
          LogGroupName: bedrockLogGroup.logGroupName,
          S3BucketName: this.pptxBucket.bucketName,
          S3Prefix: "bedrock-logs",
          BedrockRoleArn: bedrockLoggingRole.roleArn,
          AccountId: this.account,
          Region: this.region,
        },
      });
    }

    // --- Transaction Search (optional, gated by features.enableTransactionSearch) ---
    // Switches X-Ray span ingestion to CloudWatch Logs (`aws/spans`), enabling
    // GenAI Observability and per-user token queries (attributes.user.id ×
    // attributes.gen_ai.usage.*). Account-level setting — independent from
    // invocation logging, which has different privacy characteristics
    // (invocation logs contain prompt text). Spans carry conversation text too:
    // the Strands tracer records messages as span events. The ADOT exporter moves
    // the content it recognises out of the spans into log records in the runtime
    // log group (`otel-rt-logs` stream), kept for observability.logRetentionDays.
    // Bedrock request/response bodies from the botocore instrumentation are off
    // (OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT=false on both runtimes).
    if (props?.enableTransactionSearch) {
      const txSearchFn = new lambda.Function(this, "TransactionSearchFn", {
        runtime: lambda.Runtime.PYTHON_3_13,
        architecture: lambda.Architecture.ARM_64,
        handler: "index.handler",
        code: lambda.Code.fromAsset(path.join(__dirname, "..", "lambdas", "transaction-search")),
        timeout: cdk.Duration.minutes(2),
        logGroup: new logs.LogGroup(this, "TransactionSearchFnLogs", {
          logGroupName: "/aws/lambda/sdpm-transaction-search",
          retention: logs.RetentionDays.ONE_WEEK,
          removalPolicy: cdk.RemovalPolicy.DESTROY,
        }),
      });

      // Account-level configuration APIs — these do not support
      // resource-scoped ARNs, so Resource must be "*".
      txSearchFn.addToRolePolicy(new iam.PolicyStatement({
        actions: [
          "xray:GetTraceSegmentDestination",
          "xray:UpdateTraceSegmentDestination",
          "logs:PutResourcePolicy",
        ],
        resources: ["*"],
      }));

      new cdk.CustomResource(this, "TransactionSearchConfig", {
        serviceToken: txSearchFn.functionArn,
        properties: {
          AccountId: this.account,
          Region: this.region,
          Partition: this.partition,
        },
      });
    }

    // --- Knowledge Base (always enabled for semantic slide search) ---
    // Previously gated by `features.searchSlides`. Now a core feature since
    // Bedrock KB + S3 Vectors costs are negligible at typical usage
    // (under $0.05/month for most deployments).
    const kbName = `sdpm-slide-kb`;
    this.vectorBucketName = `sdpm-slide-vectors`;
    this.vectorIndexName = `${kbName}-index`;
    this.kbSsmParamName = `/sdpm/kb-id`;

    {
      // KB execution role (assumed by Amazon Bedrock)
      const kbRole = new iam.Role(this, "KbRole", {
        assumedBy: new iam.ServicePrincipal("bedrock.amazonaws.com"),
      });
      kbRole.addToPolicy(new iam.PolicyStatement({
        actions: ["s3:GetObject", "s3:PutObject", "s3:ListBucket"],
        resources: [this.pptxBucket.bucketArn, `${this.pptxBucket.bucketArn}/*`],
      }));
      kbRole.addToPolicy(new iam.PolicyStatement({
        actions: ["bedrock:InvokeModel"],
        resources: [`arn:aws:bedrock:${this.region}::foundation-model/amazon.titan-embed-text-v2:0`],
      }));
      kbRole.addToPolicy(new iam.PolicyStatement({
        actions: ["s3vectors:*"],
        resources: ["*"],
      }));

      // KB Provisioner Lambda (Custom Resource)
      const provisionerFn = new lambda.Function(this, "KbProvisionerFn", {
        runtime: lambda.Runtime.PYTHON_3_13,
        architecture: lambda.Architecture.ARM_64,
        handler: "index.handler",
        code: lambda.Code.fromAsset(path.join(__dirname, "..", "lambdas", "kb-provisioner")),
        timeout: cdk.Duration.minutes(5),
        environment: { SSM_KB_ID_PARAM: this.kbSsmParamName },
        logGroup: new logs.LogGroup(this, "KbProvisionerLogGroup", {
          logGroupName: `/aws/lambda/sdpm-kb-provisioner`,
          retention: logs.RetentionDays.ONE_WEEK,
          removalPolicy: cdk.RemovalPolicy.DESTROY,
        }),
      });
      provisionerFn.addToRolePolicy(new iam.PolicyStatement({
        actions: [
          "bedrock:CreateKnowledgeBase", "bedrock:GetKnowledgeBase", "bedrock:DeleteKnowledgeBase",
          "bedrock:CreateDataSource", "bedrock:DeleteDataSource", "bedrock:ListDataSources",
          "s3vectors:CreateVectorBucket", "s3vectors:GetVectorBucket", "s3vectors:DeleteVectorBucket",
          "s3vectors:CreateIndex", "s3vectors:GetIndex", "s3vectors:DeleteIndex", "s3vectors:ListIndexes",
          "sts:GetCallerIdentity",
        ],
        resources: ["*"],
      }));
      provisionerFn.addToRolePolicy(new iam.PolicyStatement({
        actions: ["ssm:PutParameter"],
        resources: [`arn:aws:ssm:${this.region}:${this.account}:parameter${this.kbSsmParamName}`],
      }));
      provisionerFn.addToRolePolicy(new iam.PolicyStatement({
        actions: ["iam:PassRole"],
        resources: [kbRole.roleArn],
      }));

      new cdk.CustomResource(this, "SlideKB", {
        serviceToken: provisionerFn.functionArn,
        properties: {
          KbName: kbName,
          RoleArn: kbRole.roleArn,
          VectorBucketName: this.vectorBucketName,
          DataSourceBucketArn: this.pptxBucket.bucketArn,
          Region: this.region,
          EmbeddingDimension: "1024",
        },
      });

      // SSM parameter for KB ID (provisioner writes the value)
      new ssm.StringParameter(this, "KbIdParam", {
        parameterName: this.kbSsmParamName,
        stringValue: "pending",  // Overwritten by provisioner
        description: "Bedrock Knowledge Base ID for slide search",
      });
    }
  }
}
