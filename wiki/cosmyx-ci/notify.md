# Problem notifications

When a CI run needs a human, the workflow calls the composite action
`.github/actions/notify`, which posts one JSON message to the Cosmyx n8n
webhook. The run summary and the issues opened by the sync stay the reference;
the notification only makes sure someone looks.

## Calling it

```yaml
- uses: actions/checkout@v4
- uses: ./.github/actions/notify
  if: failure()
  env:
    COSMYX_WEBHOOK_URL: ${{ secrets.COSMYX_WEBHOOK_URL }}
    COSMYX_WEB_CREDENTIALS: ${{ secrets.COSMYX_WEB_CREDENTIALS }}
  with:
    problem: build-failed
    summary: Cosmyx build failed on macos
    items: '[{"kind": "job", "id": "app (macos)", "url": "..."}]'
```

The repository must be checked out: the action runs
`just -f scripts/cosmyx/ci/justfile notify`, which runs `notify.py send`.
Inputs and secrets reach the script through the environment only, never
through its command line. The action never fails the job: a missing secret, a
bad input or a webhook error is reported in the run summary and the step still
succeeds.

Locally: `just -f scripts/cosmyx/ci/justfile notify --problem build-failed --dry-run`
prints the payload and sends nothing.

## Inputs

| Input | Meaning |
|---|---|
| `problem` | `sync-replay-failed`, `sync-safety-refused`, `guard-upstream-changed`, `prs-in-conflict`, `build-failed` or `release-failed` |
| `items` | JSON array of `{ "kind", "id", "url" }`; `kind` is `pr`, `file`, `job` or `commit`; `url` is optional |
| `summary` | one line |

At most 100 items are sent (the summary says how many were left out); the
summary is cut to 300 characters and every value is flattened to one line.

## Payload

```json
{
  "schema": "cosmyx-ci-notify/1",
  "repository": "Cosmyx/OrcaSlicer",
  "workflow": "Cosmyx upstream sync",
  "problem": "sync-replay-failed",
  "summary": "Replay of ci/cosmyx failed on upstream 8f7fe7b",
  "run_url": "https://github.com/Cosmyx/OrcaSlicer/actions/runs/123",
  "branch": "DEV",
  "sha": "<40 hex>",
  "items": [ { "kind": "pr", "id": "126", "url": "https://github.com/Cosmyx/OrcaSlicer/pull/126" } ]
}
```

`repository`, `workflow`, `run_url`, `branch` and `sha` come from the
`GITHUB_*` variables of the run (empty when unset). The payload never holds
file contents.

## Delivery

- `POST` with `Content-Type: application/json` and the header
  `token: <COSMYX_WEB_CREDENTIALS>` (the n8n Header Auth credential).
- `COSMYX_WEBHOOK_URL` unset: `Notification skipped: COSMYX_WEBHOOK_URL is not
  set`. `COSMYX_WEB_CREDENTIALS` unset: the same line for it; nothing is sent
  without credentials.
- A trailing line break in the credentials is ignored; one inside the value is
  refused, since it cannot travel in a header.
- Redirects are not followed, so the token is never resent to another address:
  a 3xx answer counts as a failure, like a 4xx or 5xx answer, a timeout (15
  seconds) or a TLS error. Each failure writes `Notification failed: <reason>`
  in the summary and exits 0.
- The webhook URL and the credentials are masked in every message.
