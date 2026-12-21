#!/usr/bin/env bash
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

# =============================================================================
# deploy.sh — Deploy spec-driven-presentation-maker via CodeBuild (no local CDK/Docker required)
#
# Usage:
#   ./scripts/deploy.sh                    # Layer 4 full stack (default)
#   ./scripts/deploy.sh --layer3           # Layer 3 only (MCP Server)
#   ./scripts/deploy.sh --layer4           # Layer 4 explicit
#   ./scripts/deploy.sh --destroy          # Tear down all stacks (SdpmOrg first, when it exists)
#   ./scripts/deploy.sh --stack "SdpmOrg --exclusively"   # Organisation pack (org.dir) alone
#
# Prerequisites:
#   - AWS CLI configured (CloudShell has this by default)
#   - Sufficient IAM permissions (AdministratorAccess recommended for first deploy)
# =============================================================================

set -euo pipefail

# Ensure we run from the repository root regardless of where the script is invoked
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "${SCRIPT_DIR}/.."

# ---- Defaults ----
REGION="${AWS_DEFAULT_REGION:-us-east-1}"
PROFILE=""
LAYER="4"
ENABLE_INVOCATION_LOGGING="false"
ENABLE_TRANSACTION_SEARCH="false"
OIDC_URL=""
ALLOWED_CLIENTS=""
WAF_IPV4=""
WAF_IPV6=""
CDK_COMMAND="deploy"
PROJECT_NAME="sdpm-deploy"
STACK=""

# ---- Load defaults from infra/config.yaml if present ----
# CLI arguments below will override these values.
CONFIG_FILE="infra/config.yaml"
if [ -f "${CONFIG_FILE}" ]; then
  _agent=$(grep -E "^\s*agent:" "${CONFIG_FILE}" | head -1 | awk '{print $2}' | tr -d '"' || true)
  _webui=$(grep -E "^\s*webUi:" "${CONFIG_FILE}" | head -1 | awk '{print $2}' | tr -d '"' || true)
  if [ "${_agent}" = "false" ] && [ "${_webui}" = "false" ]; then
    LAYER="3"
  fi

  # Deprecation check: features.searchSlides is removed — search is always on
  _search=$(grep -E "^\s*searchSlides:" "${CONFIG_FILE}" | head -1 | awk '{print $2}' | tr -d '"' || true)
  if [ -n "${_search}" ]; then
    echo "⚠️  Notice: \`features.searchSlides\` has been removed. Semantic slide search is now always enabled." >&2
    echo "   Please remove this option from ${CONFIG_FILE}. See docs/en/cost.md for cost estimates." >&2
  fi

  # Read enableInvocationLogging (new key), falling back to legacy `observability`
  # (`features.observability: true`; the top-level `observability:` section has no value on its line)
  _eil=$(grep -E "^\s*enableInvocationLogging:" "${CONFIG_FILE}" | head -1 | awk '{print $2}' | tr -d '"' || true)
  _obs=$(grep -E "^\s*observability:\s*[^[:space:]#]" "${CONFIG_FILE}" | head -1 | awk '{print $2}' | tr -d '"' || true)
  if [ -n "${_eil}" ]; then
    ENABLE_INVOCATION_LOGGING="${_eil}"
  elif [ -n "${_obs}" ]; then
    echo "⚠️  Notice: \`features.observability\` is deprecated. Use \`features.enableInvocationLogging\` instead." >&2
    ENABLE_INVOCATION_LOGGING="${_obs}"
  fi

  # Read enableTransactionSearch (CloudWatch Transaction Search — per-user token queries)
  _ets=$(grep -E "^\s*enableTransactionSearch:" "${CONFIG_FILE}" | head -1 | awk '{print $2}' | tr -d '"' || true)
  if [ -n "${_ets}" ]; then
    ENABLE_TRANSACTION_SEARCH="${_ets}"
  fi

  # WAF IPv4/IPv6: collect list items under each key
  WAF_IPV4=$(awk '/allowedIpV4AddressRanges:/{f=1;next} f && /^[[:space:]]*-/{gsub(/["]/,"",$2); printf "%s,", $2; next} f && !/^[[:space:]]*-/{f=0}' "${CONFIG_FILE}" | sed 's/,$//')
  WAF_IPV6=$(awk '/allowedIpV6AddressRanges:/{f=1;next} f && /^[[:space:]]*-/{gsub(/["]/,"",$2); printf "%s,", $2; next} f && !/^[[:space:]]*-/{f=0}' "${CONFIG_FILE}" | sed 's/,$//')
  _oidc=$(grep -E "^\s*oidcDiscoveryUrl:" "${CONFIG_FILE}" | head -1 | sed -E 's/^[^:]+:\s*"?([^"]*)"?\s*$/\1/' || true)
  [ -n "${_oidc}" ] && OIDC_URL="${_oidc}"
fi

# ---- Parse arguments ----
usage() {
  cat <<EOF
Usage: $(basename "$0") [OPTIONS]

Deploy spec-driven-presentation-maker to AWS via CodeBuild. No local CDK or Docker required.

Options:
  --region REGION          Deploy region (default: \$AWS_DEFAULT_REGION or us-east-1)
  --profile PROFILE        AWS CLI profile

  --layer3                 Layer 3 only — MCP Server (no Agent, no Web UI)
  --layer4                 Layer 4 full stack — Agent + Web UI (default)
  --enable-invocation-logging  Enable Bedrock Model Invocation Logging
  --enable-transaction-search  Enable CloudWatch Transaction Search (per-user token queries)
  --observability          (Deprecated) Alias for --enable-invocation-logging

  --oidc-url URL           External IdP OIDC Discovery URL
  --allowed-clients IDS    Comma-separated JWT allowed client IDs

  --waf-ipv4 CIDRS         Comma-separated IPv4 CIDR ranges for WAF (e.g. "1.2.3.4/32,10.0.0.0/8")
  --waf-ipv6 CIDRS         Comma-separated IPv6 CIDR ranges for WAF

  --destroy                Destroy all stacks (SdpmOrg first, when it exists)
  --stack ARGS             CDK stack selector/flags (e.g. "SdpmRuntime --exclusively")
                           Default: --all
                           "SdpmOrg --exclusively" deploys the organisation pack at
                           org.dir (infra/config.yaml); no other deploy touches it

  -h, --help               Show this help

Note:
  Semantic slide search (Bedrock KB + S3 Vectors) is always enabled.
  The previous --search flag and features.searchSlides option have been removed.
  See docs/en/cost.md for cost estimates.
EOF
  exit 0
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --region)         REGION="$2"; shift 2 ;;
    --profile)        PROFILE="$2"; shift 2 ;;
    --layer3)         LAYER="3"; shift ;;
    --layer4)         LAYER="4"; shift ;;
    --search)
      echo "⚠️  Notice: --search has been removed. Semantic slide search is now always enabled." >&2
      shift ;;
    --enable-invocation-logging)
      ENABLE_INVOCATION_LOGGING="true"; shift ;;
    --enable-transaction-search)
      ENABLE_TRANSACTION_SEARCH="true"; shift ;;
    --observability)
      echo "⚠️  Notice: --observability is deprecated. Use --enable-invocation-logging instead." >&2
      ENABLE_INVOCATION_LOGGING="true"; shift ;;
    --oidc-url)       OIDC_URL="$2"; shift 2 ;;
    --allowed-clients) ALLOWED_CLIENTS="$2"; shift 2 ;;
    --waf-ipv4)       WAF_IPV4="$2"; shift 2 ;;
    --waf-ipv6)       WAF_IPV6="$2"; shift 2 ;;
    --destroy)        CDK_COMMAND="destroy"; shift ;;
    --stack)          STACK="$2"; shift 2 ;;
    -h|--help)        usage ;;
    *)                echo "Unknown option: $1"; usage ;;
  esac
done

# Derive stack flags from layer selection
if [ "$LAYER" = "3" ]; then
  STACK_AGENT="false"
  STACK_WEB_UI="false"
else
  STACK_AGENT="true"
  STACK_WEB_UI="true"
fi

# ---- Organisation pack (only when --stack names SdpmOrg) ----
# A deploy of every stack, or of other stacks, leaves the pack alone: CodeBuild gets an
# empty SDPM_ORG_PACK and its app has no SdpmOrg. Naming SdpmOrg adds the pack at org.dir
# (infra/config.yaml) to the source zip, without copying it, and points SDPM_ORG_PACK at it.
ORG_PACK=""
ORG_PACK_NAME=""
if [[ "${STACK}" =~ (^|[[:space:]])SdpmOrg([[:space:]]|$) ]]; then
  _org_dir=""
  if [ -f "${CONFIG_FILE}" ]; then
    # dir: under the top-level org: key (same awk approach as the WAF ranges above)
    _org_dir=$(awk '/^org:/{f=1;next} f && /^[^[:space:]#]/{f=0} f && /^[[:space:]]+dir:/{sub(/^[[:space:]]+dir:[[:space:]]*/, ""); sub(/[[:space:]]+#.*$/, ""); gsub(/^["'"'"']|["'"'"']$/, ""); print; exit}' "${CONFIG_FILE}")
  fi
  if [ -z "${_org_dir}" ]; then
    echo "ERROR: --stack names SdpmOrg, but org.dir is not set in ${CONFIG_FILE}." >&2
    echo "Nothing was uploaded." >&2
    exit 1
  fi
  case "${_org_dir}" in
    "~") _org_dir="${HOME}" ;;
    "~/"*) _org_dir="${HOME}/${_org_dir#"~/"}" ;;
  esac
  case "${_org_dir}" in
    /*) ;;
    *) _org_dir="$(pwd)/${_org_dir}" ;;
  esac
  if [ -d "${_org_dir}" ]; then
    ORG_PACK="$(cd "${_org_dir}" && pwd)"
    ORG_PACK_NAME=".org-pack"
    # zip follows links, so a link inside the pack would bring in files from outside it.
    # The checks refuse links too; stop here, before anything is uploaded.
    _links=$(find -H "${ORG_PACK}" -path '*/.git' -prune -o -type l -print)
    if [ -n "${_links}" ]; then
      echo "ERROR: the organisation pack contains symbolic links:" >&2
      echo "${_links}" | sed 's/^/  /' >&2
      echo "Nothing was uploaded." >&2
      exit 1
    fi
  elif [ -f "${_org_dir}" ] && [[ "${_org_dir}" == *.zip || "${_org_dir}" == *.ZIP ]]; then
    ORG_PACK="$(cd "$(dirname "${_org_dir}")" && pwd)/$(basename "${_org_dir}")"
    ORG_PACK_NAME=".org-pack.zip"
  elif [ -e "${_org_dir}" ]; then
    echo "ERROR: org.dir ${_org_dir} is not a folder or a .zip file." >&2
    echo "Nothing was uploaded." >&2
    exit 1
  else
    echo "ERROR: org.dir ${_org_dir} not found." >&2
    echo "Nothing was uploaded." >&2
    exit 1
  fi
  echo "Organisation pack: ${ORG_PACK}"
fi

# Build AWS CLI options
AWS_OPTS="--region ${REGION}"
if [ -n "$PROFILE" ]; then
  AWS_OPTS="${AWS_OPTS} --profile ${PROFILE}"
fi

# ---- Resolve account ID ----
ACCOUNT_ID=$(aws sts get-caller-identity ${AWS_OPTS} --query Account --output text)
echo "Account: ${ACCOUNT_ID}"
echo "Region:  ${REGION}"
echo "Layer:   ${LAYER}"
echo "InvocationLogging: ${ENABLE_INVOCATION_LOGGING}"
echo "WAF v4:  ${WAF_IPV4:-(none)}"
echo "WAF v6:  ${WAF_IPV6:-(none)}"
echo "Command: ${CDK_COMMAND}"
echo ""

# ---- Check existing MIL configuration ----
if [ "${ENABLE_INVOCATION_LOGGING}" = "true" ] && [ "${CDK_COMMAND}" = "deploy" ]; then
  EXISTING_MIL=$(aws bedrock get-model-invocation-logging-configuration ${AWS_OPTS} \
    --query 'loggingConfig.cloudWatchConfig.logGroupName' --output text 2>/dev/null || echo "None")
  if [ "${EXISTING_MIL}" != "None" ] && [ -n "${EXISTING_MIL}" ]; then
    echo "⚠️  WARNING: Bedrock Model Invocation Logging is already configured in this account/region."
    echo "   Existing log group: ${EXISTING_MIL}"
    echo "   Skipping --enable-invocation-logging to preserve the existing configuration."
    echo ""
    ENABLE_INVOCATION_LOGGING="false"
  fi
fi

# ---- S3 bucket for source upload ----
# The "-an" suffix places the bucket in the S3 account regional namespace, where only
# this account can create a bucket with this name. Every call against the bucket also
# passes --expected-bucket-owner, so the script stops unless the bucket belongs to
# ${ACCOUNT_ID}. There is no fallback to a global-namespace name.
SOURCE_BUCKET="${PROJECT_NAME}-${ACCOUNT_ID}-${REGION}-an"

if HEAD_ERR=$(aws s3api head-bucket --bucket "${SOURCE_BUCKET}" --expected-bucket-owner "${ACCOUNT_ID}" ${AWS_OPTS} 2>&1 >/dev/null); then
  echo "Source bucket: ${SOURCE_BUCKET}"
elif [[ "${HEAD_ERR}" == *"(404)"* ]]; then
  echo "Creating source bucket: ${SOURCE_BUCKET}"
  CREATE_ARGS=(--bucket "${SOURCE_BUCKET}" --bucket-namespace account-regional)
  if [ "${REGION}" != "us-east-1" ]; then
    CREATE_ARGS+=(--create-bucket-configuration "LocationConstraint=${REGION}")
  fi
  # create-bucket takes no --expected-bucket-owner; the account regional namespace
  # guarantees that a bucket created under this name belongs to this account.
  if ! CREATE_ERR=$(aws s3api create-bucket "${CREATE_ARGS[@]}" ${AWS_OPTS} 2>&1 >/dev/null); then
    if [[ "${CREATE_ERR}" == *"Unknown options"* ]]; then
      echo "ERROR: The AWS CLI is too old to create a bucket in the S3 account regional namespace." >&2
      echo "  Installed: $(aws --version 2>&1)" >&2
      echo "  Update to AWS CLI v2 2.34.8 or later and run deploy.sh again." >&2
    else
      echo "ERROR: Could not create source bucket ${SOURCE_BUCKET} in the S3 account regional namespace in ${REGION}." >&2
      echo "${CREATE_ERR}" | sed -e '/^[[:space:]]*$/d' -e 's/^/  /' >&2
      echo "  The account regional namespace is not available in Middle East (Bahrain) and Middle East (UAE)." >&2
      echo "  deploy.sh does not fall back to a global-namespace bucket name." >&2
    fi
    echo "Nothing was uploaded." >&2
    exit 1
  fi
  # New bucket only: an existing bucket keeps its own configuration.
  aws s3api put-public-access-block \
    --bucket "${SOURCE_BUCKET}" \
    --public-access-block-configuration "BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true" \
    --expected-bucket-owner "${ACCOUNT_ID}" \
    ${AWS_OPTS} > /dev/null
  aws s3api put-bucket-lifecycle-configuration \
    --bucket "${SOURCE_BUCKET}" \
    --lifecycle-configuration '{"Rules":[{"ID":"expire-source-zips","Status":"Enabled","Filter":{"Prefix":"source/"},"Expiration":{"Days":7}}]}' \
    --expected-bucket-owner "${ACCOUNT_ID}" \
    ${AWS_OPTS} > /dev/null
else
  echo "ERROR: Source bucket ${SOURCE_BUCKET} is not owned by account ${ACCOUNT_ID} or cannot be accessed." >&2
  echo "${HEAD_ERR}" | sed -e '/^[[:space:]]*$/d' -e 's/^/  /' >&2
  echo "Nothing was uploaded. Check that the caller has S3 permissions for this bucket in ${REGION}." >&2
  exit 1
fi

# ---- Zip and upload source ----
echo "Packaging source..."
TMPDIR=$(mktemp -d)
SOURCE_ZIP="${TMPDIR}/source.zip"

# Zip the repo, excluding unnecessary files to keep the archive small
zip -r "${SOURCE_ZIP}" . \
  -x ".git/*" \
  -x ".kiro/*" \
  -x ".agents/*" \
  -x ".worktrees/*" \
  -x ".venv/*" \
  -x "venv/*" \
  -x "*/.venv/*" \
  -x "__pycache__/*" \
  -x "*.pyc" \
  -x "infra/cdk.out/*" \
  -x "infra/node_modules/*" \
  -x "web-ui/node_modules/*" \
  -x "web-ui/.next/*" \
  -x "web-ui/build/*" \
  -x "sdpm/assets/aws/*" \
  -x "sdpm/assets/material/*" \
  -x "sdpm/assets/lucide/*" \
  -x ".ruff_cache/*" \
  -x ".pytest_cache/*" \
  -x ".DS_Store" \
  -x "_plan_*" \
  -x "tmp/*" \
  -x ".ash/*" \
  > /dev/null

# The organisation pack goes in through a link named .org-pack(.zip) at the zip's root.
# zip follows links unless -y is given, so the pack is not copied to disk first
# (CloudShell has 1 GB, too little for a copy and the zip of a large pack).
if [ -n "${ORG_PACK}" ]; then
  mkdir "${TMPDIR}/pack-root"
  ln -s "${ORG_PACK}" "${TMPDIR}/pack-root/${ORG_PACK_NAME}"
  if [ "${ORG_PACK_NAME}" = ".org-pack" ]; then
    (cd "${TMPDIR}/pack-root" && zip -r "${SOURCE_ZIP}" .org-pack -x '.org-pack/.git/*' > /dev/null)
  else
    # Already compressed: stored as it is.
    (cd "${TMPDIR}/pack-root" && zip -0 "${SOURCE_ZIP}" .org-pack.zip > /dev/null)
  fi
  _zip_mb=$(( $(wc -c < "${SOURCE_ZIP}") / 1024 / 1024 ))
  if [ "${_zip_mb}" -gt 900 ]; then
    echo "ERROR: The source zip with the organisation pack is ${_zip_mb} MB; CloudShell has a 1 GB limit — deploy from a machine with more disk space." >&2
    echo "Nothing was uploaded." >&2
    rm -rf "${TMPDIR}"
    exit 1
  fi
fi

SOURCE_KEY="source/$(date +%Y%m%d-%H%M%S).zip"
echo "Uploading to s3://${SOURCE_BUCKET}/${SOURCE_KEY} ..."
aws s3api put-object \
  --bucket "${SOURCE_BUCKET}" \
  --key "${SOURCE_KEY}" \
  --body "${SOURCE_ZIP}" \
  --expected-bucket-owner "${ACCOUNT_ID}" \
  ${AWS_OPTS} > /dev/null
rm -rf "${TMPDIR}"

# Verify upload
if ! aws s3api head-object --bucket "${SOURCE_BUCKET}" --key "${SOURCE_KEY}" --expected-bucket-owner "${ACCOUNT_ID}" ${AWS_OPTS} > /dev/null 2>&1; then
  echo "ERROR: Upload verification failed — ${SOURCE_KEY} not found in S3."
  echo "The zip may be too large for the available disk space (CloudShell has 1GB limit)."
  exit 1
fi

# ---- CodeBuild service role ----
ROLE_NAME="${PROJECT_NAME}-role"
ROLE_ARN="arn:aws:iam::${ACCOUNT_ID}:role/${ROLE_NAME}"

# Create role if it doesn't exist
# Note: get-role outputs to stdout even on success, so redirect both streams
if ! aws iam get-role --role-name "${ROLE_NAME}" ${AWS_OPTS} > /dev/null 2>&1; then
  echo "Creating CodeBuild service role: ${ROLE_NAME}"

  # Trust policy for CodeBuild
  TRUST_POLICY='{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"codebuild.amazonaws.com"},"Action":"sts:AssumeRole"}]}'

  aws iam create-role \
    --role-name "${ROLE_NAME}" \
    --assume-role-policy-document "${TRUST_POLICY}" \
    ${AWS_OPTS} > /dev/null

  # CDK deploy needs broad permissions — AdministratorAccess for simplicity.
  # In production, scope this down to the specific services used.
  aws iam attach-role-policy \
    --role-name "${ROLE_NAME}" \
    --policy-arn "arn:aws:iam::aws:policy/AdministratorAccess" \
    ${AWS_OPTS}

  echo "Waiting for role propagation..."
  sleep 10
else
  echo "CodeBuild service role already exists: ${ROLE_NAME}"
fi

# ---- Create or update CodeBuild project ----
# AWS CLI shorthand syntax cannot embed JSON arrays in --environment,
# so we write the full JSON to a temp file and use --cli-input-json.
ENV_VARS_JSON=$(cat <<EOF
[
  {"name":"STACK_AGENT",                      "value":"${STACK_AGENT}",                  "type":"PLAINTEXT"},
  {"name":"STACK_WEB_UI",                     "value":"${STACK_WEB_UI}",                 "type":"PLAINTEXT"},
  {"name":"FEATURE_ENABLE_INVOCATION_LOGGING","value":"${ENABLE_INVOCATION_LOGGING}",    "type":"PLAINTEXT"},
  {"name":"FEATURE_ENABLE_TRANSACTION_SEARCH","value":"${ENABLE_TRANSACTION_SEARCH}",    "type":"PLAINTEXT"},
  {"name":"AUTH_OIDC_URL",                    "value":"${OIDC_URL}",                     "type":"PLAINTEXT"},
  {"name":"AUTH_ALLOWED_CLIENTS",             "value":"${ALLOWED_CLIENTS}",              "type":"PLAINTEXT"},
  {"name":"WAF_IPV4",                         "value":"${WAF_IPV4}",                     "type":"PLAINTEXT"},
  {"name":"WAF_IPV6",                         "value":"${WAF_IPV6}",                     "type":"PLAINTEXT"},
  {"name":"CDK_COMMAND",                      "value":"${CDK_COMMAND}",                  "type":"PLAINTEXT"},
  {"name":"STACK",                            "value":"${STACK}",                        "type":"PLAINTEXT"},
  {"name":"SDPM_ORG_PACK",                    "value":"${ORG_PACK_NAME}",                "type":"PLAINTEXT"}
]
EOF
)

ENVIRONMENT_JSON=$(cat <<EOF
{
  "type": "ARM_CONTAINER",
  "image": "aws/codebuild/amazonlinux-aarch64-standard:3.0",
  "computeType": "BUILD_GENERAL1_LARGE",
  "privilegedMode": true,
  "environmentVariables": ${ENV_VARS_JSON}
}
EOF
)

SOURCE_JSON="{\"type\":\"S3\",\"location\":\"${SOURCE_BUCKET}/${SOURCE_KEY}\"}"

# Check if project exists
if aws codebuild batch-get-projects --names "${PROJECT_NAME}" ${AWS_OPTS} \
    --query 'projects[0].name' --output text 2>/dev/null | grep -q "${PROJECT_NAME}"; then

  echo "Updating CodeBuild project: ${PROJECT_NAME}"
  aws codebuild update-project \
    --name "${PROJECT_NAME}" \
    --source "${SOURCE_JSON}" \
    --environment "${ENVIRONMENT_JSON}" \
    --service-role "arn:aws:iam::${ACCOUNT_ID}:role/${ROLE_NAME}" \
    ${AWS_OPTS} > /dev/null
else
  echo "Creating CodeBuild project: ${PROJECT_NAME}"
  aws codebuild create-project \
    --name "${PROJECT_NAME}" \
    --source "${SOURCE_JSON}" \
    --artifacts '{"type":"NO_ARTIFACTS"}' \
    --environment "${ENVIRONMENT_JSON}" \
    --service-role "arn:aws:iam::${ACCOUNT_ID}:role/${ROLE_NAME}" \
    --timeout-in-minutes 60 \
    ${AWS_OPTS} > /dev/null
fi

# ---- SdpmOrg goes first on a full teardown ----
# SdpmOrg imports SdpmData's resource bucket exports, and the CodeBuild app of a teardown
# has no SdpmOrg (SDPM_ORG_PACK is empty), so cdk destroy --all would stop at SdpmData.
if [ "${CDK_COMMAND}" = "destroy" ] && [ -z "${STACK}" ]; then
  if ORG_STACK_ERR=$(aws cloudformation describe-stacks --stack-name SdpmOrg ${AWS_OPTS} \
      --query 'Stacks[0].StackName' --output text 2>&1 >/dev/null); then
    echo ""
    echo "Deleting SdpmOrg first: it uses SdpmData's resource bucket..."
    aws cloudformation delete-stack --stack-name SdpmOrg ${AWS_OPTS}
    if ! aws cloudformation wait stack-delete-complete --stack-name SdpmOrg ${AWS_OPTS}; then
      echo "ERROR: SdpmOrg could not be deleted, so the other stacks were left as they are." >&2
      echo "Check the SdpmOrg events in the CloudFormation console, then run --destroy again." >&2
      exit 1
    fi
    echo "SdpmOrg deleted."
  elif [[ "${ORG_STACK_ERR}" != *"does not exist"* ]]; then
    echo "ERROR: Could not check whether SdpmOrg exists, so nothing was destroyed:" >&2
    echo "${ORG_STACK_ERR}" >&2
    exit 1
  fi
fi

# ---- Start build ----
echo ""
echo "Starting CodeBuild..."
BUILD_ID=$(aws codebuild start-build \
  --project-name "${PROJECT_NAME}" \
  --source-type-override S3 \
  --source-location-override "${SOURCE_BUCKET}/${SOURCE_KEY}" \
  --environment-variables-override "${ENV_VARS_JSON}" \
  ${AWS_OPTS} \
  --query 'build.id' --output text)

echo "Build ID: ${BUILD_ID}"
echo ""

# ---- Tail build logs ----
# CodeBuild streams logs to CloudWatch Logs at /aws/codebuild/<project>
LOG_GROUP="/aws/codebuild/${PROJECT_NAME}"

echo "Waiting for build to start..."
sleep 5

# Poll build status and stream logs
LAST_TOKEN=""
while true; do
  # Get build status
  BUILD_STATUS=$(aws codebuild batch-get-builds \
    --ids "${BUILD_ID}" \
    ${AWS_OPTS} \
    --query 'builds[0].buildStatus' --output text)

  BUILD_PHASE=$(aws codebuild batch-get-builds \
    --ids "${BUILD_ID}" \
    ${AWS_OPTS} \
    --query 'builds[0].currentPhase' --output text)

  # Try to get log stream name
  LOG_STREAM=$(aws codebuild batch-get-builds \
    --ids "${BUILD_ID}" \
    ${AWS_OPTS} \
    --query 'builds[0].logs.streamName' --output text 2>/dev/null || echo "None")

  if [ "${LOG_STREAM}" != "None" ] && [ -n "${LOG_STREAM}" ]; then
    # Fetch new log events
    if [ -z "${LAST_TOKEN}" ]; then
      LOG_OUTPUT=$(aws logs get-log-events \
        --log-group-name "${LOG_GROUP}" \
        --log-stream-name "${LOG_STREAM}" \
        --start-from-head \
        ${AWS_OPTS} 2>/dev/null || echo '{"events":[],"nextForwardToken":""}')
    else
      LOG_OUTPUT=$(aws logs get-log-events \
        --log-group-name "${LOG_GROUP}" \
        --log-stream-name "${LOG_STREAM}" \
        --next-token "${LAST_TOKEN}" \
        ${AWS_OPTS} 2>/dev/null || echo '{"events":[],"nextForwardToken":""}')
    fi

    # Print new log messages
    echo "${LOG_OUTPUT}" | python3 -c "
import sys, json
data = json.load(sys.stdin)
for event in data.get('events', []):
    print(event.get('message', ''), end='')
" 2>/dev/null || true

    # Update token for next iteration
    NEW_TOKEN=$(echo "${LOG_OUTPUT}" | python3 -c "
import sys, json
data = json.load(sys.stdin)
print(data.get('nextForwardToken', ''))
" 2>/dev/null || echo "")
    if [ -n "${NEW_TOKEN}" ]; then
      LAST_TOKEN="${NEW_TOKEN}"
    fi
  fi

  # Check if build is complete
  if [ "${BUILD_STATUS}" != "IN_PROGRESS" ]; then
    echo ""
    echo "========================================="
    echo "  Build ${BUILD_STATUS}"
    echo "  Phase: ${BUILD_PHASE}"
    echo "========================================="

    if [ "${BUILD_STATUS}" = "SUCCEEDED" ]; then
      echo ""
      echo "Deployment complete!"
      echo ""

      # Fetch and display key endpoints from CloudFormation outputs
      SITE_URL=$(aws cloudformation describe-stacks \
        --stack-name SdpmWebUi ${AWS_OPTS} \
        --query 'Stacks[0].Outputs[?OutputKey==`SiteUrl`].OutputValue' \
        --output text 2>/dev/null || echo "")

      USER_POOL_ID=$(aws cloudformation describe-stacks \
        --stack-name SdpmAuth ${AWS_OPTS} \
        --query 'Stacks[0].Outputs[?OutputKey==`UserPoolId`].OutputValue' \
        --output text 2>/dev/null || echo "")

      if [ -n "${SITE_URL}" ]; then
        COGNITO_CONSOLE_URL="https://${REGION}.console.aws.amazon.com/cognito/v2/idp/user-pools/${USER_POOL_ID}/users?region=${REGION}"

        echo "========================================="
        echo "  CloudFront URL      : ${SITE_URL}"
        echo "  Cognito User Pool   : ${COGNITO_CONSOLE_URL}"
        echo "========================================="
        echo ""
        echo "1. Open the Cognito User Pool console to create a user"
        echo "2. Open the CloudFront URL to access the Web UI"
      fi

      # MCP connection info (available for both Layer 3 and Layer 4)
      MCP_SERVER_URL=$(aws cloudformation describe-stacks \
        --stack-name SdpmRuntime ${AWS_OPTS} \
        --query 'Stacks[0].Outputs[?OutputKey==`McpServerUrl`].OutputValue' \
        --output text 2>/dev/null || echo "")
      MCP_CLIENT_ID=$(aws cloudformation describe-stacks \
        --stack-name SdpmRuntime ${AWS_OPTS} \
        --query 'Stacks[0].Outputs[?OutputKey==`McpOAuthClientId`].OutputValue' \
        --output text 2>/dev/null || echo "")

      if [ -n "${MCP_SERVER_URL}" ] && [ "${MCP_SERVER_URL}" != "None" ]; then
        echo ""
        echo "========================================="
        echo "  MCP Server URL      : ${MCP_SERVER_URL}"
        if [ -n "${MCP_CLIENT_ID}" ] && [ "${MCP_CLIENT_ID}" != "None" ]; then
          echo "  OAuth Client ID     : ${MCP_CLIENT_ID}"
        fi
        echo "========================================="
      fi

      if [ -z "${SITE_URL}" ] && [ -z "${MCP_SERVER_URL}" ]; then
        echo "Check CloudFormation outputs for endpoints."
      fi

      exit 0
    else
      echo ""
      echo "Build failed. Check the logs above for details."
      echo "Console: https://${REGION}.console.aws.amazon.com/codesuite/codebuild/projects/${PROJECT_NAME}/build/${BUILD_ID}"
      exit 1
    fi
  fi

  sleep 5
done
