# 0098. Signing settings from the existing secrets, OIDC subject by workflow

## Status

Accepted. Supersedes 0091 and 0093. Which builds sign is set by 0232.

## Context

The repository already holds the Azure settings of the previous Cosmyx
pipeline as secrets, not variables: `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`,
`AZURE_SUBSCRIPTION_ID`, `AZURE_TRUSTED_SIGNING_ENDPOINT`,
`AZURE_CODE_SIGNING_NAME` (the signing account) and `AZURE_CERT_PROFILE_NAME`.
It has no repository variables. A step's `if:` cannot read the `secrets`
context. The previous pipeline ran its build job in the GitHub environment
`azure-signing`, so its Entra federated credential names the subject
`repo:Cosmyx/OrcaSlicer:environment:azure-signing`.

Ways to get an OIDC subject Azure accepts:

- (a) Add `environment: azure-signing` to the `build_orca` job. That is an edit
  to an upstream job header, next to `runs-on` and the `env:` block upstream
  edits on every Jsign or NSIS bump. The job is reusable and runs every leg
  (Linux, macOS, both Windows arches, pull requests included), so each leg would
  create a deployment record, wait on any protection rule of the environment
  and see its environment secrets.
- (b) Keep the default subject `repo:Cosmyx/OrcaSlicer:ref:refs/heads/<branch>`
  with one federated credential per signed branch. Every new branch to sign
  (integration, release, a dispatched feature branch) needs an Azure change
  first, and an application holds at most 20 credentials.
- (c) Set the repository's OIDC subject template to the claims
  `repository_owner_id`, `repository_id` and `workflow`. The subject becomes
  `repository_owner_id:94719957:repository_id:677761253:workflow:<name>`,
  where `<name>` is the calling workflow ("Build all" for `build_orca.yml`).
  One credential per signing workflow covers every branch; no upstream line
  changes. The template is a repository setting, not a file.

## Decision

- Option (c): one Entra federated credential per workflow that signs. Only
  "Build all" signs Windows (0232), so one credential is needed:
  `repository_owner_id:94719957:repository_id:677761253:workflow:Build all`.
  The setup steps are in `wiki/cosmyx/windows-signing.md`.
- The setup step of `build_orca.yml` passes the six secrets to the
  `cosmyx-sign` action as inputs. The action's first step checks them: none set,
  signing is off (a notice, the `enabled` output is `false`); some set, the
  step fails and names the missing ones; all set, `enabled` is `true`. The sign
  and verify steps run on `steps.cosmyx_sign.outputs.enabled == 'true'`. No
  job-level `env` line is added to expose a secret.
- Upstream's own signing steps stay skipped on our repository: their condition
  requires `github.repository == 'OrcaSlicer/OrcaSlicer'`.

## Consequences

- Without the secrets (forks) the build is unchanged and unsigned.
- Security: anyone with write access can push a branch and run "Build all"
  on it, including a modified copy of that workflow, and get a signing token.
  Signing is as trusted as write access to the repository; the release-ref
  test of 0232 limits cost, it is not a security boundary. Pull requests from
  forks get no OIDC token and no secrets. The numeric IDs keep a renamed or
  re-created repository from matching.
- A workflow other than "Build all" (the Cosmyx dev build) gets a subject no
  credential matches; it never reaches "Log in to Azure" because its runs do
  not sign (0232).
- Changing the subject template breaks the login (`AADSTS70021`) until the
  credential is updated to match.
- Removing it: delete the three `# Cosmyx` steps in `build_orca.yml`, the
  federated credential, and reset the subject template if nothing else uses it.
