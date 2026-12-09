# Run notifications

Every run of the upstream sync and of the Cosmyx build calls the composite
action `.github/actions/notify`, which posts one JSON message to the Cosmyx
n8n webhook, success and dry runs included: n8n decides what deserves
attention, the CI never filters (decision 0253). The run summary and the
issues opened by the sync stay the reference; the notification only makes sure
someone knows.

## Calling it

```yaml
- uses: actions/checkout@v4
- uses: ./.github/actions/notify
  if: always()
  env:
    COSMYX_WEBHOOK_URL: ${{ secrets.COSMYX_WEBHOOK_URL }}
    COSMYX_WEB_CREDENTIALS: ${{ secrets.COSMYX_WEB_CREDENTIALS }}
  with:
    problem: build-failed
    outcome: failure
    summary: Cosmyx build (dev) failed in tests
    items: '[{"kind": "job", "id": "tests: failure", "url": "..."}]'
    context: '{"mode": "dev", "os": "all", "dry_run": false}'
```

The repository must be checked out: the action runs
`just -f scripts/cosmyx/ci/justfile notify`, which runs `notify.py send`.
Inputs and secrets reach the script through the environment only, never
through its command line. The action never fails the job: a missing secret, a
bad input, a failed lookup or a webhook error is reported in the run summary
and the step still succeeds.

Locally: `just -f scripts/cosmyx/ci/justfile notify --problem build-failed --dry-run --no-lookup`
prints the payload and sends nothing.

### Who sends what

| Workflow | Job | Problem |
|---|---|---|
| upstream sync | `notify` (every run, `sync-outcome`) | `sync-done`, or `sync-replay-failed` / `sync-safety-refused` with the failed jobs |
| upstream sync | `branches` (when a pull request is in conflict) | `prs-in-conflict` |
| upstream sync | `guard` (when a copied file changed) | `guard-upstream-changed` |
| build | `notify` (every run, `build-plan outcome`) | `build-done`, or `build-failed` / `release-failed` with the failed jobs |

A sync run whose only failure is the guard on a copied file sends only the
guard's notification.

## Inputs

| Input | Meaning |
|---|---|
| `problem` | `sync-replay-failed`, `sync-safety-refused`, `guard-upstream-changed`, `prs-in-conflict`, `build-failed`, `release-failed`, `sync-done` or `build-done` |
| `outcome` | `success`, `failure` or `cancelled`; empty: `success` for `*-done`, else `failure` |
| `items` | JSON array of `{ "kind", "id", "url", "details" }`; `kind` is `pr`, `file`, `job` or `commit`; `url` and `details` are optional |
| `summary` | one line |
| `context` | JSON object with any of the context keys below from `parent_branch` on |
| `release` | JSON `{ "url", "assets": [{ "name", "url" }] }` of the draft release; empty for none |

The details a producer may pass: `pr` -> `head`, `parent_pr`,
`conflict_files`; `file` -> `upstream_commits`, `lines_changed`. The others
are looked up. An unknown key is a usage error, so nothing unplanned (such as
file contents) can slip into the payload.

## Payload

Schema `cosmyx-ci-notify/2`. Every field of version 1 is kept with the same
meaning; the others are new. Every key is always present: an unknown value is
`null`, never guessed.

```json
{
  "schema": "cosmyx-ci-notify/2",
  "repository": "Cosmyx/OrcaSlicer",
  "workflow": "Cosmyx build",
  "problem": "build-failed",
  "outcome": "failure",
  "summary": "Cosmyx build (dev) failed in tests",
  "run_url": "https://github.com/Cosmyx/OrcaSlicer/actions/runs/123",
  "branch": "DEV",
  "sha": "<40 hex>",
  "context": { "workflow": "Cosmyx build", "event": "workflow_dispatch", "...": "..." },
  "items": [ { "kind": "job", "id": "tests: failure", "url": "...", "details": { "...": "..." } } ],
  "artifacts": [ { "name": "...", "size_bytes": 1, "expires_at": "...", "url": "...", "api_download_url": "..." } ],
  "release": null,
  "truncated": false
}
```

`repository`, `workflow`, `run_url`, `branch` and `sha` come from the
`GITHUB_*` variables of the run (empty when unset).

### `context`

| Key | Meaning |
|---|---|
| `workflow` | workflow name |
| `event` | `schedule`, `workflow_dispatch`, ... |
| `rerun` | `true` when `run_attempt` > 1 |
| `actor`, `triggering_actor` | login that started the run, and the one that started this attempt |
| `run_number`, `run_attempt` | numbers |
| `started_at` | ISO 8601 UTC start of the run (looked up) |
| `duration_seconds` | seconds from `started_at` to the notification |
| `branch` | branch of the run |
| `parent_branch` | build: base of a pull request run, else base of the open pull request whose head is the branch, else `null`; sync: upstream branch |
| `mode`, `os`, `dry_run` | build inputs (`dry_run` also for the sync) |
| `version`, `profile_version` | build: display version and profile version from the `plan` job |
| `upstream_sha` | sync: upstream commit DEV is built from |
| `dev_sha`, `previous_dev_sha` | sync: DEV after the run, and before it |
| `dev_changed` | sync: `true` when DEV was pushed (never in a dry run) |
| `rebased_prs` | sync: pull requests rebased onto the new DEV |
| `guard_other_changed` | sync: upstream `.github` paths that changed but are not copied |

### `items[].details`

| Kind | Keys |
|---|---|
| `job` | `job_name`, `job_url`, `failed_step` (first failed step, else first cancelled), `log_tail` |
| `pr` | `title`, `head`, `author`, `parent_pr` (pull request it is stacked on), `conflict_files` |
| `file` | `upstream_commits` (`[{sha, title, author, url}]`, newest first, since the reviewed commit), `lines_changed` |

`commit` items carry no details. A job item `<job>: <result>` is matched to
the failed jobs of the run whose display name holds the words of `<job>`
(`app-macos` -> `App macOS arm64 / Build OrcaSlicer`).

`log_tail` is the job log as GitHub serves it, already masked by GitHub, cut
to the 30 non-empty lines before its last `##[error]` line, without
timestamps, colours or control characters, 300 characters per line and 6000
in all. It is masked again like every other string.

### `artifacts` and `release`

`artifacts` lists, for build problems only (`null` elsewhere or when the
lookup failed), the run's unexpired artifacts, oldest first, at most 50:
`name`, `size_bytes`, `expires_at`, `url` (browser link
`https://github.com/<repo>/actions/runs/<run>/artifacts/<id>`) and
`api_download_url` (REST `archive_download_url`). The browser link needs a
signed-in GitHub user with access to the repository, the API link a token;
both stop working when the artifact expires (7 days in dev mode).
Intermediate artifacts the run already deleted are not listed.

`release` is the draft release of a release build, read back by the `publish`
job: its `url` and each asset's browser download link. It is `null` in dev
mode, in a release dry run and when the publish job did not finish. A draft is
only visible to people with write access to the repository.

## Lookups and permissions

The action sets `GH_TOKEN` to the job token. `notify.py` reads, over the REST
API: the run (start time, actors), its jobs and the logs of failed ones, its
artifacts, and pull requests. Every job that notifies needs:

| Permission | For |
|---|---|
| `actions: read` | the run, its jobs, logs and artifacts |
| `pull-requests: read` | title, author and head of a pull request; base of the branch's pull request |

The sync workflow grants `actions: read` at workflow level (its other jobs
already have `pull-requests: write`); both `notify` jobs grant `contents:
read`, `actions: read` and `pull-requests: read`. A log download redirects to
signed storage: the redirect is followed without the token, and only over
https.

A lookup that fails (no token, HTTP error, timeout of 15 seconds, unexpected
answer) leaves its values `null` and adds `Lookup failed (<what>): <reason>`
to the run summary. `--no-lookup` turns lookups off.

## Bounds

At most 100 items, 20 entries per list (conflict files, upstream commits,
rebased pull requests, other changes, release assets), 50 artifacts; values
are flattened to one line and cut to 500 characters (summary and titles 300).
The encoded payload stays under 64 KiB: log tails are cut to their last 10
lines, then dropped, then item details are dropped from the last item back,
then items from the end. Any cut sets `truncated: true` and adds a line to the
run summary.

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
- The webhook URL, the credentials and the job token are masked in every
  message and in every string of the payload.
