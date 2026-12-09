# 0244. CI problem notifications through n8n

## Status

Accepted. Amended by decision 0253: every run is notified, schema 2. Amended
by decision 0254: the CI opens no issue, the notification is the report.

## Context

The upstream sync runs twice a day without anyone watching, and a failed
build or release is only seen when someone opens the Actions tab. GitHub's own
e-mails go to whoever triggered the run, not to the people who must act. The
Cosmyx automation already runs on n8n, with a webhook protected by a header
credential.

## Decision

- One composite action, `.github/actions/notify`, called by the workflows when
  a run needs a human. It runs `notify.py send` through the `notify` recipe.
- One JSON payload, `cosmyx-ci-notify/1`: repository, workflow, problem, one
  line of summary, run URL, branch, sha and a bounded list of items (pull
  requests, files, jobs, commits) with ids and links only, never file contents.
- Problems are a closed list: `sync-replay-failed`, `sync-safety-refused`,
  `guard-upstream-changed`, `prs-in-conflict`, `build-failed`,
  `release-failed`.
- The webhook URL (`COSMYX_WEBHOOK_URL`) and the credential
  (`COSMYX_WEB_CREDENTIALS`, sent as header `token`) come from the
  environment only and are masked in every message. Redirects are not
  followed, so the credential never reaches another address.
- A notification never fails the job: a missing secret, a bad input or any
  webhook error is written in the run summary and the step succeeds.

## Consequences

- The run summary and the issues opened by the sync remain the reference; a
  lost notification loses no information.
- Pointing the notifications elsewhere is a change of secrets, not of code,
  as long as the receiver accepts the payload and the `token` header.
- Removing the notifications means deleting the action, `notify.py` and the
  calls to the action in the workflows.
