#!/bin/sh

python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt

# must have gcloud installed
gcloud auth login
gcloud auth application-default login

export GOOGLE_CLOUD_PROJECT="cmpe138-project-1"
export BQ_LOCATION="US"
gcloud config set project "$GOOGLE_CLOUD_PROJECT"
gcloud auth application-default set-quota-project "$GOOGLE_CLOUD_PROJECT"
gcloud services enable bigquery.googleapis.com --project="$GOOGLE_CLOUD_PROJECT"

# Python virtual env must already be set up
python src/app.py
