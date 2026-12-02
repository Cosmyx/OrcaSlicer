#!/usr/bin/env bash
# Job hook of the Cosmyx self-hosted macOS runner (wiki/cosmyx/mac-runner.md,
# decision 0231). The runner's .env points ACTIONS_RUNNER_HOOK_JOB_STARTED and
# ACTIONS_RUNNER_HOOK_JOB_COMPLETED to a copy of this script, so it runs before
# and after every job, as the runner account.
#
# A job that is cancelled or crashes skips its own cleanup steps. This removes
# what such a job may leave for the next one:
# - temporary signing keychains (cosmyx-signing*, made by the cosmyx-sign-macos
#   action) and search list entries whose keychain file is gone;
# - a default keychain pointing to one of them (reset to the login keychain
#   when the account has one);
# - disk images still mounted under the runner's work folder.
# The runner already empties its _temp folder; actions/checkout cleans the
# workspace. Everything here is best effort: the hook never fails a job.

set -u

# Work folder: COSMYX_RUNNER_WORK from the runner's .env, else the parent of
# RUNNER_TEMP when the runner provides it.
work_root="${COSMYX_RUNNER_WORK:-}"
if [ -z "$work_root" ] && [ -n "${RUNNER_TEMP:-}" ]; then
  work_root=$(dirname "$RUNNER_TEMP")
fi

unquote() {
  sed -e 's/^[[:space:]]*"//' -e 's/"[[:space:]]*$//'
}

# A keychain is stale when it is a temporary signing keychain or its file is gone.
is_stale() {
  case "$(basename "$1")" in
    cosmyx-signing*) return 0 ;;
  esac
  [ ! -e "$1" ]
}

kept=()
removed=()
while IFS= read -r keychain; do
  [ -n "$keychain" ] || continue
  if is_stale "$keychain"; then
    removed+=("$keychain")
  else
    kept+=("$keychain")
  fi
done < <(security list-keychains -d user 2> /dev/null | unquote)

for keychain in ${removed[@]+"${removed[@]}"}; do
  if [ -e "$keychain" ]; then
    security delete-keychain "$keychain" > /dev/null 2>&1 || true
  fi
  echo "cosmyx job cleanup: removed keychain $keychain"
done
if [ "${#removed[@]}" -gt 0 ]; then
  security list-keychains -d user -s ${kept[@]+"${kept[@]}"} > /dev/null 2>&1 || true
fi

default=$(security default-keychain -d user 2> /dev/null | unquote)
if [ -n "$default" ] && is_stale "$default"; then
  login="$HOME/Library/Keychains/login.keychain-db"
  if [ -e "$login" ]; then
    security default-keychain -d user -s "$login" > /dev/null 2>&1 || true
    echo "cosmyx job cleanup: default keychain reset to the login keychain"
  fi
fi

if [ -n "$work_root" ]; then
  # "mount" prints "<device> on <mount point> (<options>)".
  mount | sed -n 's/^.* on \(.*\) (.*)$/\1/p' | while IFS= read -r point; do
    case "$point" in
      "$work_root"/*)
        hdiutil detach -force "$point" > /dev/null 2>&1 || true
        echo "cosmyx job cleanup: detached $point"
        ;;
    esac
  done
fi

exit 0
