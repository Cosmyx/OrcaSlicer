# Run notifications

Every run of the upstream sync, of the Cosmyx build and of the integration check calls the composite
action `.github/actions/notify`, which posts one JSON message to the Cosmyx
n8n webhook, success and dry runs included: n8n decides what deserves
attention, the CI never filters (decision 0253). The CI opens no GitHub issue
(decision 0254): the notification, with the run summary, is the report, so its
items carry what is needed to act (the rebase command of a pull request, the
upstream comparison of a guarded file, the link of a new release).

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
| upstream sync | `targets` (when the targets file cannot be read) | `sync-replay-failed` |
| upstream sync | `Sync <target>`, step `outcome` (every run, once per target, `sync-outcome`) | `sync-done`, or `sync-replay-failed` / `sync-safety-refused` / `twin-behind` (twin check failed) with the target's job |
| upstream sync | `Sync <target>`, step `branches` (when a pull request would conflict) | `prs-in-conflict` |
| upstream sync | `Sync <target>`, step `releases` (while upstream has a newer stable release than the pinned tag) | `upstream-release-available` |
| upstream sync | `Sync <target>`, step `twin` (while the target's twin CI branch has not replayed every CI commit of its source: for DEV, time to dispatch Cosmyx DEV) | `twin-behind`, one `commit` item per missing commit |
| upstream sync | `Sync <target>`, step `guard` (when a copied file changed) | `guard-upstream-changed` |
| Cosmyx DEV | `Rebuild DEV`, step `outcome` (every run, `dev-outcome`) | `sync-done`, or `twin-conflict` (an adaptation of the twin no longer applies: the adaptation as a `commit` item, one `file` item per file in conflict) / `sync-replay-failed` / `sync-safety-refused` with the job |
| Cosmyx DEV | `Rebuild DEV`, steps `branches` and `guard` | `prs-in-conflict`, `guard-upstream-changed`, as in the sync |
| build | `notify` (every run, `build-plan outcome`) | `build-done` (dev) or `release-done` (release), or `build-failed` / `release-failed` with the failed jobs |
| release | `notify` (only when `prepare` failed: the build never ran) | `release-failed` with the job |
| integration | `Integration check`, step `Notify` (every run, [integration.md](integration.md)) | `integration-report`: outcome `success` with one `pr` item per open pull request to DEV, conflicts included; `failure` with the job when the check failed before its report or its push was refused |

A sync target whose only failure is the guard on a copied file sends only the
guard's notification. Every sync and Cosmyx DEV notification names its
`target` and `upstream_ref` in the context; Cosmyx DEV's also `ci_ref`,
`twin_sha` and `previous_twin_sha`. The scheduled sync never regenerates DEV
(`"mode": "manual"`): its `Sync DEV` job only sends `sync-done` (DEV left as
it is), `upstream-release-available` and `twin-behind`. `upstream-release-available` is sent on every
run while the newer release exists: n8n deduplicates it on `target` and the
release tag.

## Inputs

Items and summaries that grow with the number of pull requests, files or
commits never go through an environment variable or a command-line argument:
Linux caps each at 128 KiB. The producing step writes them to files under
`RUNNER_TEMP` with `notify.write_outputs`, which sets the outputs
`notify_items_file`, `notify_summary_file` and `notify_summary`, and the
workflow passes the paths as `items-file` and `summary-file`. The inline
`items` and `summary` stay for short fixed values and as the fallback when a
file is not set or cannot be read (a warning says so).

| Input | Meaning |
|---|---|
| `problem` | `sync-replay-failed`, `sync-safety-refused`, `guard-upstream-changed`, `prs-in-conflict`, `build-failed`, `release-failed`, `sync-done`, `build-done`, `release-done`, `upstream-release-available`, `twin-behind`, `twin-conflict` or `integration-report` |
| `outcome` | `success`, `failure` or `cancelled`; empty: `success` for `*-done`, `upstream-release-available`, `twin-behind` and `integration-report`, else `failure` |
| `items` | JSON array of `{ "kind", "id", "url", "details" }`; `kind` is `pr`, `file`, `job`, `commit` or `release`; `url` and `details` are optional |
| `items-file` | path of a file holding the `items` JSON; wins over `items` when set |
| `summary` | one line |
| `summary-file` | path of a file holding the summary; wins over `summary` when set |
| `context` | JSON object with any of the context keys below from `parent_branch` on |
| `release` | JSON `{ "url", "assets": [{ "name", "url" }], "changelog" }` of the draft release; `changelog` optional; empty for none |

The details a producer may pass: `pr` -> `head`, `parent_pr`,
`conflict_files`, `rebase_command`, `mergeable`, `conflicts_with`, `attribution`, `reason`; `file` -> `upstream_commits`,
`lines_changed`, `change`, `renamed_to`, `copies`, `compare_url`; `release` ->
`name`, `published_at`. The others are looked up. An unknown key is a usage error, so nothing unplanned (such as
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
| `parent_branch` | build: base of a pull request run, else base of the open pull request whose head is the branch, else `null`; sync: the target's upstream reference (same as `upstream_ref`) |
| `target` | sync: the branch the notification is about (`Upstream`, `DEV`), from `.github/cosmyx/sync-targets.json`; integration: the integration branch (`integration/<version>`) |
| `upstream_ref` | sync: the upstream branch, tag or sha the target is built from (`main`, `v2.5.3`) |
| `mode`, `os`, `dry_run` | build inputs (`dry_run` also for the sync) |
| `version`, `profile_version` | build: display version and profile version from the `plan` job; integration: the version of the integration branch |
| `upstream_sha` | sync: upstream commit the target is built from |
| `dev_sha`, `previous_dev_sha` | sync: the target's tip after the run, and before it; integration: the DEV tip tested |
| `dev_changed` | sync: `true` when the target was pushed (never in a dry run) |
| `rebased_prs` | sync: always `[]`; the sync no longer rebases pull requests (decision 0254), the key stays for schema 2 |
| `guard_other_changed` | sync: upstream `.github` paths that changed but are not copied |
| `ci_ref` | Cosmyx DEV: the `ci/cosmyx` commit the twin replays up to |
| `twin_sha`, `previous_twin_sha` | Cosmyx DEV: the twin CI branch's tip on the fork once the run ended, and its tip before when the run moved it (else `null`) |

### `items[].details`

| Kind | Keys |
|---|---|
| `job` | `job_name`, `job_url`, `failed_step` (first failed step, else first cancelled), `log_tail` |
| `pr` | `title`, `head`, `author`, `parent_pr` (pull request it is stacked on), `conflict_files`, `rebase_command` (the exact command that rebases it by hand), `mergeable` (integration report: `true` when it merges onto DEV without conflict, alone and after the pull requests before it), `conflicts_with` (integration report: the earlier pull requests its cumulative merge conflicts with; `[]` when it conflicts with DEV itself or merges), `attribution` (integration report: `"approximate"` when no earlier pull request could be tied to the conflict, so `conflicts_with` lists every one merged before; absent otherwise), `reason` (integration report: why it was not tested; `mergeable` is then `null`) |
| `file` | `upstream_commits` (`[{sha, title, author, url}]`, newest first, since the reviewed commit), `lines_changed`, `change` (`changed`, `deleted`, `renamed`), `renamed_to`, `copies` (our files concerned), `compare_url` (upstream comparison since its reviewed commit) |
| `release` | `name`, `published_at`; the item's `id` is the tag and its `url` the release page |

`commit` items carry no details. A job item `<job>: <result>` is matched to
the failed jobs of the run through an explicit table of display names
(`JOB_NAMES` in `notify_github.py`): each workflow job id maps to the `name:`
of the job in `build.yml`, `upstream-sync.yml`, `dev.yml` or `integration.yml`, its matrix expanded (the
build legs come from `build_plan.LEGS`). A job of a reusable workflow shows as
`<caller name> / <job name>` and is matched on its caller part (`app-macos` ->
`App macOS arm64 / Build OrcaSlicer`). The sync names its item after its
matrix leg (`Sync DEV: failure`): a key that is not in the table matches only
the job with exactly that display name, so the notification of one target
never picks up the job of another. A test checks the table against the
workflows (the sync legs come from `.github/cosmyx/sync-targets.json`), so
renaming a job or a target without the table fails the CI tests.

`log_tail` comes from the end of the job log as GitHub serves it, already
masked by GitHub. Only the last 512 KiB are read: a `Range` request, or, when
the storage ignores it, a stream that keeps the last bytes and gives up past
64 MiB. When the beginning was not read, its first partial line is dropped and
the run summary says so. The text is masked again first, then cut to the 30
non-empty lines before its last `##[error]` line, without timestamps, colours
or control characters, 300 characters per line and 6000 in all.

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
job: its `url` and each asset's browser download link, and `changelog`, the
release notes the plan rendered (the global and the profiles changelogs, see
[release](release.md)) as Markdown: the one field that keeps its line breaks,
masked and cut to 6000 characters, and the first thing dropped (set to
`null`) after the assets when the payload is over its byte limit. `url` is
`null` and `assets` empty when there is no draft (a dry run, a failed or
unfinished publish job) but the plan rendered notes; `release` is `null` in
dev mode and when there are neither. A draft is only visible to people with
write access to the repository.

## Lookups and permissions

The action sets `GH_TOKEN` to the job token. `notify.py` reads, over the REST
API: the run (start time, actors), its jobs and the logs of failed ones, its
artifacts, and pull requests. Every job that notifies needs:

| Permission | For |
|---|---|
| `actions: read` | the run, its jobs, logs and artifacts |
| `pull-requests: read` | title, author and head of a pull request; base of the branch's pull request |

The sync workflow grants `contents: write`, `pull-requests: write` (the
conflict comment) and `actions: read` at workflow level, and no
`issues: write`; the integration workflow grants `contents: write` (the
integration branch), `pull-requests: read` and `actions: read`; the build's `notify` job grants `contents: read`,
`actions: read` and `pull-requests: read`. A log download redirects to
signed storage: the redirect is followed without the token, and only over
https.

A lookup that fails (no token, HTTP error, timeout of 15 seconds, connection
dropped mid-answer, TLS error, an answer that is not strict JSON) leaves its
values `null` and adds `Lookup failed (<what>): <reason>` to the run summary.
An answer of the wrong shape degrades field by field: a value of an unexpected
type (a string where a login object is expected, a float where an integer is)
is `null`. `--no-lookup` turns lookups off; the looked-up values are then
`null` without any note in the run summary.

## Bounds

At most 100 items, 20 entries per list (conflict files, upstream commits,
rebased pull requests, other changes, release assets), 50 artifacts; values
are masked, then flattened to one line and cut to 500 characters (summary and
titles 300), so a cut never leaves part of a secret visible.
The encoded payload stays under 64 KiB. Cuts are made in this order, stopping
as soon as it fits: log tails to their last 10 lines, log tails, item details
from the last item back, artifacts from the end, release assets from the end,
items from the end, then every string of the payload to 64 characters. Any cut
sets `truncated: true` and adds a line to the run summary.
Every run summary note is masked, then flattened to one line and cut to 300
characters, so error text quoted in a note can never add a line.

The payload is always strict JSON in UTF-8: NaN and infinities become `null`
and lone surrogates (which JSON input may carry) are replaced, so encoding
cannot fail. Invalid input still exits 2 without a traceback.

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
