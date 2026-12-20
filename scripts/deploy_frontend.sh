#!/usr/bin/env bash
# Deploy the verified frontend to a manually deployed Amplify Hosting app.
# The existing SAM API is reused. No credentials are embedded in code.
set -euo pipefail
cd "$(dirname "$0")/.."
REGION="${AWS_REGION:-ap-south-1}"
BRANCH="${AMPLIFY_BRANCH:-main}"
STACK="${WINTERSAFE_STACK:-wintersafe-ai-fog-mode}"
for cmd in aws npm python3 zip curl; do
  command -v "$cmd" >/dev/null || { echo "Missing required tool: $cmd" >&2; exit 1; }
done
aws sts get-caller-identity --region "$REGION" >/dev/null
API="${VITE_API_BASE_URL:-$(aws cloudformation describe-stacks --region "$REGION" --stack-name "$STACK" --query 'Stacks[0].Outputs[?OutputKey==`ApiBaseUrl`].OutputValue | [0]' --output text)}"
[[ "$API" == https://* ]] || { echo "No valid API URL. Set VITE_API_BASE_URL or deploy the SAM stack first." >&2; exit 1; }
python3 -m scripts.build_offline_replay
python3 scripts/validate_fixtures.py
(cd web && npm ci && VITE_API_BASE_URL="$API" npm run build)
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
(cd web/dist && zip -qr "$TMP/site.zip" .)
APP="${AMPLIFY_APP_ID:-}"
if [[ -z "$APP" ]]; then
  [[ "${CREATE_AMPLIFY_APP:-0}" == 1 ]] || { echo "Set AMPLIFY_APP_ID for an existing manual hosting app, or CREATE_AMPLIFY_APP=1 to explicitly create one." >&2; exit 1; }
  APP="$(aws amplify create-app --region "$REGION" --name wintersafe-fog-mode --platform WEB --query app.appId --output text)"
  echo "Created Amplify app: $APP (reuse with AMPLIFY_APP_ID=$APP)"
fi
if ! aws amplify get-branch --region "$REGION" --app-id "$APP" --branch-name "$BRANCH" >/dev/null 2>&1; then
  aws amplify create-branch --region "$REGION" --app-id "$APP" --branch-name "$BRANCH" >/dev/null
fi
aws amplify create-deployment --region "$REGION" --app-id "$APP" --branch-name "$BRANCH" > "$TMP/deployment.json"
JOB="$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["jobId"])' "$TMP/deployment.json")"
UPLOAD="$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["zipUploadUrl"])' "$TMP/deployment.json")"
curl --fail --silent --show-error -T "$TMP/site.zip" "$UPLOAD"
aws amplify start-deployment --region "$REGION" --app-id "$APP" --branch-name "$BRANCH" --job-id "$JOB" >/dev/null
for _ in $(seq 1 90); do
  STATUS="$(aws amplify get-job --region "$REGION" --app-id "$APP" --branch-name "$BRANCH" --job-id "$JOB" --query job.summary.status --output text)"
  case "$STATUS" in
    SUCCEED) DOMAIN="$(aws amplify get-app --region "$REGION" --app-id "$APP" --query app.defaultDomain --output text)"
             echo "Deployed: https://$BRANCH.$DOMAIN"; exit 0 ;;
    FAILED|CANCELLED) echo "Amplify deployment $STATUS" >&2; exit 1 ;;
  esac
  sleep 5
done
echo "Deployment still running; check Amplify job $JOB" >&2
exit 1
