#!/usr/bin/env bash
set -euo pipefail

: "${GOOGLE_CLOUD_PROJECT:?Set GOOGLE_CLOUD_PROJECT before deploying.}"

SERVICE_NAME="${SERVICE_NAME:-ai-occasion-stylist-api}"
REGION="${GOOGLE_CLOUD_LOCATION:-us-central1}"

gcloud run deploy "${SERVICE_NAME}" \
  --source . \
  --project "${GOOGLE_CLOUD_PROJECT}" \
  --region "${REGION}" \
  --allow-unauthenticated \
  --set-env-vars "GOOGLE_CLOUD_PROJECT=${GOOGLE_CLOUD_PROJECT},GOOGLE_CLOUD_LOCATION=${REGION}"
