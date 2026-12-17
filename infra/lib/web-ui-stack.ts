// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0
// Security: This stack follows AWS security best practices for sample code.
// For production use, review and enhance IAM policies, encryption, and logging.
/**
 * Web UI Stack — S3 + Amazon CloudFront + Amazon API Gateway + Lambda.
 *
 * Static hosting for Next.js (output: "export"). No Git or Amplify needed.
 * Amazon Cognito User Pool is received from AuthStack (not created here).
 * `cdk deploy --all` deploys everything including the web UI.
 *
 * aws-exports.json is written to S3 via custom resource after all
 * resources are created, so the frontend picks up correct values at runtime.
 */

import * as cdk from "aws-cdk-lib";
import * as apigatewayv2 from "aws-cdk-lib/aws-apigatewayv2";
import * as apigatewayv2_authorizers from "aws-cdk-lib/aws-apigatewayv2-authorizers";
import * as apigatewayv2_integrations from "aws-cdk-lib/aws-apigatewayv2-integrations";
import * as cloudfront from "aws-cdk-lib/aws-cloudfront";
import * as origins from "aws-cdk-lib/aws-cloudfront-origins";
import * as cr from "aws-cdk-lib/custom-resources";
import * as dynamodb from "aws-cdk-lib/aws-dynamodb";
import * as iam from "aws-cdk-lib/aws-iam";
import * as lambda from "aws-cdk-lib/aws-lambda";
import * as logs from "aws-cdk-lib/aws-logs";
import * as s3 from "aws-cdk-lib/aws-s3";
import * as s3deploy from "aws-cdk-lib/aws-s3-deployment";
import * as ssm from "aws-cdk-lib/aws-ssm";
import { CfnWebACLAssociation } from "aws-cdk-lib/aws-wafv2";
import { Construct } from "constructs";
import * as fs from "fs";
import * as path from "path";
import { CommonWebAcl } from "./construct/common-web-acl";
import { AUTH_SSM_PARAMS, WEB_UI_SITE_URL_PARAM } from "./auth-stack";

/**
 * A Content-Security-Policy of the Web UI pages (`web-ui` or `web-ui-report-only` in
 * sdpm/sdpm/engine/html/outer_page_csp.json, also read by web-ui/next.config.ts), with each
 * `{name}` replaced by `values[name]` (an empty value drops the source, a repeated one is kept
 * once): `decks` is where decks are served from, `backends` what
 * the page calls besides itself.
 */
export function outerPagePolicy(entry: "web-ui" | "web-ui-report-only", values: Record<string, string>): string {
  const file = path.join(__dirname, "..", "..", "sdpm", "sdpm", "engine", "html", "outer_page_csp.json");
  const directives = (JSON.parse(fs.readFileSync(file, "utf-8")) as Record<string, Record<string, string[]>>)[entry];
  const source = (s: string): string => {
    const key = /^\{(\w+)\}$/.exec(s)?.[1];
    if (key === undefined) return s;
    if (!(key in values)) throw new Error(`outer_page_csp.json ${entry}: no value for {${key}}`);
    return values[key];
  };
  return Object.entries(directives)
    .map(([name, sources]) => [name, ...new Set(sources.map(source).filter((s) => s !== ""))].join(" "))
    .join("; ");
}

interface WebUiStackProps extends cdk.StackProps {
  /** Amazon DynamoDB table from DataStack. */
  table: dynamodb.TableV2;
  /** S3 bucket for PPTX output. */
  pptxBucket: s3.Bucket;
  /** S3 bucket for references/templates (read-only for styles). */
  resourceBucket: s3.Bucket;
  /** Agent Runtime ARN. */
  agentRuntimeArn: string;
  /** Amazon Bedrock AgentCore Memory ID for chat history retrieval. */
  memoryId?: string;
  /** Amazon Bedrock KB ID (empty if KB not enabled). */
  kbId?: string;
  /** S3 Vector Bucket name (empty if KB not enabled). */
  vectorBucketName?: string;
  /** S3 Vector Index name (empty if KB not enabled). */
  vectorIndexName?: string;
  /** CloudFront WAF WebACL ARN (from CloudFrontWafStack in us-east-1). */
  webAclId?: string;
  /** Allowed IPv4 CIDR ranges for regional WAF. */
  allowedIpV4AddressRanges?: string[];
  /** Allowed IPv6 CIDR ranges for regional WAF. */
  allowedIpV6AddressRanges?: string[];
  /**
   * auth.programmaticClient is enabled: the REST API also accepts tokens of the
   * programmatic client (its ID read from SSM, published by AuthStack).
   */
  programmaticClient?: boolean;
  /** Default model ID for the chat task (for "Default" badge in Settings). */
  defaultChatModelId: string;
  /** Default model ID for the create task (for "Default" badge in Settings). */
  defaultCreateModelId: string;
  /** Allowed models with resolved display metadata. */
  allowedModels: Array<{
    modelId: string;
    displayName: string;
    description?: string;
    /** Capable enough for slide generation (Create picker). */
    composable?: boolean;
    /** Listed under the "Recommended" group in the picker. */
    recommended?: boolean;
  }>;
}

export class WebUiStack extends cdk.Stack {
  /** Amazon CloudFront site URL (needed by AuthStack for callback URLs). */
  public readonly siteUrl: string;

  constructor(scope: Construct, id: string, props: WebUiStackProps) {
    super(scope, id, props);

    // --- Read shared Auth values from SSM Parameter Store ---
    // Decouples this stack from AuthStack: no cross-stack CloudFormation
    // Export/Import. See docs/internal/ssm-cross-stack-refs.md.
    const userPoolId = ssm.StringParameter.valueForStringParameter(
      this, AUTH_SSM_PARAMS.userPoolId,
    );
    const webClientId = ssm.StringParameter.valueForStringParameter(
      this, AUTH_SSM_PARAMS.webClientId,
    );
    const mcpCustomScope = ssm.StringParameter.valueForStringParameter(
      this, AUTH_SSM_PARAMS.mcpCustomScope,
    );

    // --- S3 bucket for static site ---
    const siteBucket = new s3.Bucket(this, "SiteBucket", {
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      encryption: s3.BucketEncryption.S3_MANAGED,
      enforceSSL: true,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
      autoDeleteObjects: true,
    });

    // --- Amazon CloudFront ---

    // CloudFront Function to rewrite directory requests to index.html
    // (S3 REST API does not support index documents for subdirectories)
    const urlRewrite = new cloudfront.Function(this, "UrlRewrite", {
      code: cloudfront.FunctionCode.fromInline(`
function handler(event) {
  var request = event.request;
  var uri = request.uri;
  if (uri.endsWith('/')) {
    request.uri += 'index.html';
  } else if (!uri.includes('.')) {
    request.uri += '/index.html';
  }
  return request;
}
`),
      runtime: cloudfront.FunctionRuntime.JS_2_0,
    });

    // --- CloudFront signing key for preview delivery ---
    const cfKeyProvisioner = new lambda.Function(this, "CfKeyProvisioner", {
      runtime: lambda.Runtime.PYTHON_3_13,
      handler: "index.handler",
      code: lambda.Code.fromAsset(path.join(__dirname, "..", "lambdas", "cf-key-provisioner")),
      timeout: cdk.Duration.minutes(2),
      logGroup: new logs.LogGroup(this, "CfKeyProvisionerLogs", {
        retention: logs.RetentionDays.ONE_WEEK,
        removalPolicy: cdk.RemovalPolicy.DESTROY,
      }),
    });
    cfKeyProvisioner.addToRolePolicy(new iam.PolicyStatement({
      actions: ["ssm:PutParameter", "ssm:GetParameter", "ssm:DeleteParameter"],
      resources: [`arn:aws:ssm:${this.region}:${this.account}:parameter/sdpm/cf-*`],
    }));

    const keyPair = new cdk.CustomResource(this, "CfSigningKey", {
      serviceToken: cfKeyProvisioner.functionArn,
      properties: {
        PrivateKeyParam: "/sdpm/cf-private-key",
        PublicKeyParam: "/sdpm/cf-public-key",
      },
    });

    const cfPublicKey = new cloudfront.PublicKey(this, "CfPublicKey", {
      encodedKey: keyPair.getAttString("PublicKeyPem"),
    });
    const keyGroup = new cloudfront.KeyGroup(this, "CfKeyGroup", {
      items: [cfPublicKey],
    });

    // --- Preview cache policy (max-age=5, ETag revalidation) ---
    const previewCachePolicy = new cloudfront.CachePolicy(this, "PreviewCachePolicy", {
      cachePolicyName: "sdpm-preview-cache",
      defaultTtl: cdk.Duration.seconds(5),
      maxTtl: cdk.Duration.hours(1),
      minTtl: cdk.Duration.seconds(0),
      enableAcceptEncodingGzip: true,
      enableAcceptEncodingBrotli: true,
      queryStringBehavior: cloudfront.CacheQueryStringBehavior.allowList("_t"),
    });

    // --- PPTX cache policy: the preview policy plus response-content-disposition ---
    // The API signs that parameter into the URL (api/index.py _pptx_download_url) so
    // S3 sends the download as "<deck title>.pptx"; a cache policy's query strings are
    // also what CloudFront forwards to the origin.
    const pptxCachePolicy = new cloudfront.CachePolicy(this, "PptxCachePolicy", {
      cachePolicyName: "sdpm-pptx-cache",
      defaultTtl: cdk.Duration.seconds(5),
      maxTtl: cdk.Duration.hours(1),
      minTtl: cdk.Duration.seconds(0),
      enableAcceptEncodingGzip: true,
      enableAcceptEncodingBrotli: true,
      queryStringBehavior: cloudfront.CacheQueryStringBehavior.allowList("_t", "response-content-disposition"),
    });

    // --- Preview origin ---
    // Cross-stack OAC causes dependency cycles in CDK (aws/aws-cdk#31462).
    // Workaround: define preview origin + OAC at L1 level via escape hatch.
    const previewOac = new cloudfront.CfnOriginAccessControl(this, "PreviewOAC", {
      originAccessControlConfig: {
        name: `sdpm-preview-oac-${this.stackName}`,
        originAccessControlOriginType: "s3",
        signingBehavior: "always",
        signingProtocol: "sigv4",
      },
    });

    const s3RegionalDomain = cdk.Fn.sub(
      "${Bucket}.s3.${AWS::Region}.amazonaws.com",
      { Bucket: props.pptxBucket.bucketName },
    );

    // --- Amazon API Gateway HTTP API (routes below; the page policy names its host) ---
    const httpApi = new apigatewayv2.HttpApi(this, "SdpmHttpApi", {
      apiName: "sdpm-api",
      corsPreflight: {
        allowOrigins: ["*"],
        allowMethods: [apigatewayv2.CorsHttpMethod.ANY],
        allowHeaders: ["Content-Type", "Authorization"],
        maxAge: cdk.Duration.hours(1),
      },
    });

    // The Web UI pages frame decks, blocks and thumbnails from the deck bucket's
    // regional host (api/html_presign.py). frame-src on the page is what stops such a
    // frame navigating itself to another site; the policy is shared with the local
    // Web UI (sdpm/sdpm/engine/html/outer_page_csp.json).
    // Content-Security-Policy-Report-Only (web-ui-report-only) is what the pages may load;
    // the browser reports a miss in the console and blocks nothing. {backends}: the REST
    // API, Cognito discovery and token endpoints (lib/auth.ts, oidc-client-ts), AgentCore
    // (services/agentCoreService.js: wss session, https stop) and the bucket's global host,
    // where the API's presigned uploads go (api/index.py s3_client).
    const decks = cdk.Fn.join("", ["https://", s3RegionalDomain]);
    const cognitoDomainPrefix = ssm.StringParameter.valueForStringParameter(
      this, AUTH_SSM_PARAMS.cognitoDomainPrefix,
    );
    const backends = cdk.Fn.join(" ", [
      httpApi.apiEndpoint,
      `https://cognito-idp.${this.region}.amazonaws.com`,
      cdk.Fn.join("", ["https://", cognitoDomainPrefix, `.auth.${this.region}.amazoncognito.com`]),
      `https://bedrock-agentcore.${this.region}.amazonaws.com`,
      `wss://bedrock-agentcore.${this.region}.amazonaws.com`,
      cdk.Fn.join("", ["https://", props.pptxBucket.bucketName, ".s3.amazonaws.com"]),
    ]);
    const pageHeaders = new cloudfront.ResponseHeadersPolicy(this, "PageHeaders", {
      comment: "Web UI pages: CSP from outer_page_csp.json (web-ui, web-ui-report-only)",
      securityHeadersBehavior: {
        contentSecurityPolicy: {
          contentSecurityPolicy: outerPagePolicy("web-ui", { decks }),
          override: true,
        },
      },
      customHeadersBehavior: {
        customHeaders: [{
          header: "Content-Security-Policy-Report-Only",
          value: outerPagePolicy("web-ui-report-only", { decks, backends }),
          override: true,
        }],
      },
    });

    const distribution = new cloudfront.Distribution(this, "Distribution", {
      defaultBehavior: {
        origin: origins.S3BucketOrigin.withOriginAccessControl(siteBucket),
        viewerProtocolPolicy: cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
        responseHeadersPolicy: pageHeaders,
        functionAssociations: [{
          function: urlRewrite,
          eventType: cloudfront.FunctionEventType.VIEWER_REQUEST,
        }],
      },
      defaultRootObject: "index.html",
      // 404 → /index.html for SPA client-side routing.
      // With OAC, S3 returns 404 (not 403) for missing keys, so this
      // fallback handles SPA routing without interfering with WAF blocks.
      errorResponses: [
        { httpStatus: 404, responseHttpStatus: 200, responsePagePath: "/index.html" },
      ],
    });

    this.siteUrl = `https://${distribution.distributionDomainName}`;

    // Add preview origin + behavior at L1 to avoid cross-stack dependency cycle
    const cfnDist = distribution.node.defaultChild as cloudfront.CfnDistribution;
    cfnDist.addPropertyOverride("DistributionConfig.Origins.1", {
      Id: "previewS3Origin",
      DomainName: s3RegionalDomain,
      S3OriginConfig: { OriginAccessIdentity: "" },
      OriginAccessControlId: previewOac.attrId,
    });
    cfnDist.addPropertyOverride("DistributionConfig.CacheBehaviors", [{
      PathPattern: "previews/*",
      TargetOriginId: "previewS3Origin",
      ViewerProtocolPolicy: "redirect-to-https",
      CachePolicyId: previewCachePolicy.cachePolicyId,
      TrustedKeyGroups: [keyGroup.keyGroupId],
      Compress: true,
    }, {
      PathPattern: "decks/*/*",
      TargetOriginId: "previewS3Origin",
      ViewerProtocolPolicy: "redirect-to-https",
      CachePolicyId: previewCachePolicy.cachePolicyId,
      TrustedKeyGroups: [keyGroup.keyGroupId],
      Compress: true,
    }, {
      PathPattern: "pptx/*",
      TargetOriginId: "previewS3Origin",
      ViewerProtocolPolicy: "redirect-to-https",
      CachePolicyId: pptxCachePolicy.cachePolicyId,
      TrustedKeyGroups: [keyGroup.keyGroupId],
      Compress: true,
    }]);

    // --- REST API Lambda ---
    const powertoolsLayer = lambda.LayerVersion.fromLayerVersionArn(
      this, "PowertoolsLayer",
      `arn:aws:lambda:${this.region}:017000801446:layer:AWSLambdaPowertoolsPythonV3-python313-x86_64:7`,
    );

    const apiLambda = new lambda.Function(this, "ApiLambda", {
      runtime: lambda.Runtime.PYTHON_3_13,
      handler: "index.handler",
      code: lambda.Code.fromAsset(path.join(__dirname, "../.."), {
        // scripts/bundle_api_lambda.sh is the one definition of the bundle
        // (dependencies, api/, shared/, the sdpm engine); CI runs the same script.
        bundling: {
          image: lambda.Runtime.PYTHON_3_13.bundlingImage,
          command: ["bash", "/asset-input/scripts/bundle_api_lambda.sh", "/asset-output"],
          local: {
            tryBundle(outputDir: string): boolean {
              const { execFileSync } = require("child_process");
              const script = path.join(__dirname, "../..", "scripts", "bundle_api_lambda.sh");
              try {
                execFileSync("bash", [script, outputDir], { stdio: "inherit" });
              } catch {
                return false;  // fall back to docker bundling
              }
              return true;
            },
          },
        },
      }),
      layers: [powertoolsLayer],
      timeout: cdk.Duration.seconds(120),
      memorySize: 512,
      environment: {
        TABLE_NAME: props.table.tableName,
        PPTX_BUCKET: props.pptxBucket.bucketName,
        RESOURCE_BUCKET: props.resourceBucket.bucketName,
        CORS_ALLOWED_ORIGINS: "*",
        POWERTOOLS_SERVICE_NAME: "sdpm-api",
        POWERTOOLS_METRICS_NAMESPACE: "sdpm",
        CF_DOMAIN: distribution.distributionDomainName,
        CF_KEY_PAIR_ID: cfPublicKey.publicKeyId,
        CF_PRIVATE_KEY_PARAM: "/sdpm/cf-private-key",
      },
    });
    // IAM: Least-privilege — API Lambda gets scoped DynamoDB and S3 access only.
    props.table.grantReadWriteData(apiLambda);
    props.pptxBucket.grantReadWrite(apiLambda);
    props.resourceBucket.grantRead(apiLambda);
    // SSM read for CloudFront signing key
    apiLambda.addToRolePolicy(new iam.PolicyStatement({
      actions: ["ssm:GetParameter"],
      resources: [`arn:aws:ssm:${this.region}:${this.account}:parameter/sdpm/cf-private-key`],
    }));

    // Amazon Bedrock AgentCore Memory read access for chat history
    if (props.memoryId) {
      apiLambda.addEnvironment("MEMORY_ID", props.memoryId);
      apiLambda.addToRolePolicy(new iam.PolicyStatement({
        actions: ["bedrock-agentcore:ListEvents"],
        resources: [`arn:aws:bedrock-agentcore:${this.region}:${this.account}:memory/${props.memoryId}`],
      }));
    }

    // KB search permissions
    if (props.kbId) {
      apiLambda.addEnvironment("KB_ID", props.kbId);
      apiLambda.addEnvironment("VECTOR_BUCKET_NAME", props.vectorBucketName ?? "");
      apiLambda.addEnvironment("VECTOR_INDEX_NAME", props.vectorIndexName ?? "");
      apiLambda.addToRolePolicy(new iam.PolicyStatement({
        actions: ["bedrock:Retrieve"],
        resources: ["*"],
      }));
      // SSM read for KB ID resolution
      apiLambda.addToRolePolicy(new iam.PolicyStatement({
        actions: ["ssm:GetParameter"],
        resources: [`arn:aws:ssm:${this.region}:${this.account}:parameter${props.kbId}`],
      }));
      if (props.vectorBucketName && props.vectorIndexName) {
        apiLambda.addToRolePolicy(new iam.PolicyStatement({
          actions: ["s3vectors:DeleteVectors", "s3vectors:GetVectors", "s3vectors:PutVectors"],
          resources: [
            `arn:aws:s3vectors:${this.region}:${this.account}:bucket/${props.vectorBucketName}/index/${props.vectorIndexName}`,
          ],
        }));
      }
    }

    const issuerUrl = `https://cognito-idp.${this.region}.amazonaws.com/${userPoolId}`;
    // The programmatic client (auth.programmaticClient) is an audience only while enabled.
    const jwtAudience = props.programmaticClient
      ? [webClientId, ssm.StringParameter.valueForStringParameter(this, AUTH_SSM_PARAMS.programmaticClientId)]
      : [webClientId];
    const jwtAuthorizer = new apigatewayv2_authorizers.HttpJwtAuthorizer("CognitoJwt", issuerUrl, {
      jwtAudience,
    });

    const lambdaIntegration = new apigatewayv2_integrations.HttpLambdaIntegration("ApiIntegration", apiLambda);

    httpApi.addRoutes({
      path: "/{proxy+}",
      methods: [apigatewayv2.HttpMethod.ANY],
      integration: lambdaIntegration,
      authorizer: jwtAuthorizer,
    });

    // OPTIONS must bypass authorizer for CORS preflight to succeed (HTTP 204)
    httpApi.addRoutes({
      path: "/{proxy+}",
      methods: [apigatewayv2.HttpMethod.OPTIONS],
      integration: lambdaIntegration,
      authorizer: new apigatewayv2.HttpNoneAuthorizer(),
    });

    // --- Deploy web-ui static files to S3 ---
    // Bundle the web-ui at synth time so changes are auto-picked up without a
    // manual `npm run build`. Prefers local Node.js; falls back to Docker.
    const webUiDir = path.join(__dirname, "../../web-ui");
    const allowedModelsJson = JSON.stringify(props.allowedModels);
    const defaultChatModelIdStr = props.defaultChatModelId;
    const defaultCreateModelIdStr = props.defaultCreateModelId;
    const deployment = new s3deploy.BucketDeployment(this, "DeploySite", {
      sources: [
        s3deploy.Source.asset(webUiDir, {
          bundling: {
            image: cdk.DockerImage.fromRegistry("node:20-slim"),
            environment: {
              NEXT_PUBLIC_ALLOWED_MODELS: allowedModelsJson,
              NEXT_PUBLIC_DEFAULT_CHAT_MODEL_ID: defaultChatModelIdStr,
              NEXT_PUBLIC_DEFAULT_CREATE_MODEL_ID: defaultCreateModelIdStr,
            },
            command: [
              "bash", "-c",
              "npm ci && npm run build:cloud && cp -r build/. /asset-output/",
            ],
            local: {
              tryBundle(outputDir: string): boolean {
                const { execSync } = require("child_process");
                try {
                  execSync("npm --version", { stdio: "ignore" });
                } catch {
                  return false;
                }
                const envForBuild = {
                  ...process.env,
                  NEXT_PUBLIC_ALLOWED_MODELS: allowedModelsJson,
                  NEXT_PUBLIC_DEFAULT_CHAT_MODEL_ID: defaultChatModelIdStr,
                  NEXT_PUBLIC_DEFAULT_CREATE_MODEL_ID: defaultCreateModelIdStr,
                };
                execSync("npm ci", { cwd: webUiDir, stdio: "inherit", env: envForBuild });
                execSync("npm run build:cloud", { cwd: webUiDir, stdio: "inherit", env: envForBuild });
                execSync(`cp -r ${webUiDir}/build/. ${outputDir}/`, { stdio: "inherit" });
                return true;
              },
            },
          },
        }),
      ],
      destinationBucket: siteBucket,
      distribution,
      distributionPaths: ["/*"],
      exclude: ["aws-exports.json", "dev/*"],
    });

    // --- Write aws-exports.json to S3 (after all resources are created) ---
    // NOTE: Cannot use JSON.stringify here — cross-stack references are CDK tokens
    // that resolve to empty strings in stringify. Use Fn.sub to let CloudFormation
    // resolve the values at deploy time.
    const awsExportsBody = cdk.Fn.sub(JSON.stringify({
      authority: "https://cognito-idp.${AWS::Region}.amazonaws.com/${UserPoolId}",
      client_id: "${ClientId}",
      redirect_uri: "${SiteUrl}",
      post_logout_redirect_uri: "${SiteUrl}",
      response_type: "code",
      scope: "openid profile email ${McpScope}",
      automaticSilentRenew: true,
      agentRuntimeArn: "${AgentRuntimeArn}",
      apiBaseUrl: "${ApiBaseUrl}",
      awsRegion: "${AWS::Region}",
    }), {
      UserPoolId: userPoolId,
      ClientId: webClientId,
      SiteUrl: this.siteUrl,
      AgentRuntimeArn: props.agentRuntimeArn,
      ApiBaseUrl: `${httpApi.apiEndpoint}/`,
      // AuthStack always publishes mcpCustomScope (non-empty), so this is
      // always appended — unlike the pre-SSM version this replaces, there is
      // no "unset" case to guard with a conditional. The template string
      // above already has the separating space before ${McpScope}.
      McpScope: mcpCustomScope,
    });

    const awsExports = new cr.AwsCustomResource(this, "WriteAwsExports", {
      onCreate: {
        service: "S3",
        action: "putObject",
        parameters: {
          Bucket: siteBucket.bucketName,
          Key: "aws-exports.json",
          Body: awsExportsBody,
          ContentType: "application/json",
        },
        physicalResourceId: cr.PhysicalResourceId.of("aws-exports-v2"),
      },
      onUpdate: {
        service: "S3",
        action: "putObject",
        parameters: {
          Bucket: siteBucket.bucketName,
          Key: "aws-exports.json",
          Body: awsExportsBody,
          ContentType: "application/json",
        },
        physicalResourceId: cr.PhysicalResourceId.of("aws-exports-v2"),
      },
      policy: cr.AwsCustomResourcePolicy.fromSdkCalls({
        resources: [`${siteBucket.bucketArn}/*`],
      }),
    });
    awsExports.node.addDependency(deployment);

    // --- Amazon CloudFront URL on the Amazon Cognito WebClient ---
    // AuthStack owns the WebClient, including its callback/logout URLs. It cannot
    // reference the CloudFront URL (that would be a circular dependency), so this
    // stack publishes the URL in SSM, and AuthStack's WebClientUrls function sets
    // the URLs to exactly the dev URL and this site URL. The custom resource runs
    // that function when the site URL is created or changes; AuthStack runs it
    // after every change to the client.
    const siteUrlParam = new ssm.StringParameter(this, "SiteUrlParam", {
      parameterName: WEB_UI_SITE_URL_PARAM,
      stringValue: this.siteUrl,
      description: "Web UI CloudFront site URL (callback/logout URL on the Cognito WebClient)",
    });
    const webClientUrls = new cdk.CustomResource(this, "WebClientUrls", {
      serviceToken: ssm.StringParameter.valueForStringParameter(this, AUTH_SSM_PARAMS.webClientUrlsFnArn),
      resourceType: "Custom::WebClientUrls",
      properties: { SiteUrl: this.siteUrl },
    });
    webClientUrls.node.addDependency(siteUrlParam);

    // --- WAF: CloudFront WebACL (from us-east-1 stack) ---
    if (props.webAclId) {
      cfnDist.addPropertyOverride("DistributionConfig.WebACLId", props.webAclId);
    }

    // --- WAF: Regional WAF for API Gateway ---
    if (props.allowedIpV4AddressRanges || props.allowedIpV6AddressRanges) {
      const regionalWaf = new CommonWebAcl(this, "RegionalWaf", {
        scope: "REGIONAL",
        allowedIpV4AddressRanges: props.allowedIpV4AddressRanges,
        allowedIpV6AddressRanges: props.allowedIpV6AddressRanges,
      });
      new CfnWebACLAssociation(this, "ApiWafAssociation", {
        resourceArn: `arn:aws:apigateway:${this.region}::/apis/${httpApi.httpApiId}/stages/$default`,
        webAclArn: regionalWaf.webAclArn,
      });
    }

    // --- Outputs ---
    new cdk.CfnOutput(this, "SiteUrl", { value: this.siteUrl });
    new cdk.CfnOutput(this, "ApiUrl", { value: httpApi.apiEndpoint });
  }
}
