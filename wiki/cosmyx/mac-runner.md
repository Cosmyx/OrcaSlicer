# Self-hosted macOS runner

The macOS jobs of "Build all" and "Cosmyx dev build" can run on an Apple
Silicon Mac of ours instead of GitHub-hosted `macos-15` runners, which are
often unavailable ("The job was not acquired by Runner of type hosted").
One repository variable switches them. Decision 0231.

## What it does

- The repository variable `COSMYX_MACOS_RUNNER` holds the runner label,
  `cosmyx-macos-arm64`. Set: every macOS job (`build_macos_arch` for arm64 and
  x86_64, `build_macos_universal`, the macOS unit tests, the dev build's
  `macos_dmg`) runs on the Mac. Empty or deleted: everything runs on
  GitHub-hosted runners, as before.
- A pull request from a fork never runs on the Mac: the runner expression falls
  back to a hosted runner whenever the pull request's head repository is not
  this repository. On top of that, workflows from fork pull requests need an
  approval for every outside contributor (Settings → Actions → General →
  "Require approval for all external contributors"; already set).
- On the Mac (`runner.environment == 'self-hosted'`), the workflows skip
  `brew install` (the tools are installed once by the administrator) and the
  signing action never touches pf. The signing keychain is temporary and is
  deleted at the end of the job; a job hook removes whatever a cancelled job
  left behind.
- The same hook empties the job's repository workspace before and after every
  job, so each job starts from an empty folder as on a fresh hosted VM. The
  runner reuses `/Volumes/CosmyxRunner/work/OrcaSlicer/OrcaSlicer` between
  jobs, and a job that checked out with `sparse-checkout` left an index that
  the next job's `actions/checkout` did not repopulate: `git status` clean,
  files missing. The hook only empties a folder that resolves (symlinks
  followed) strictly inside the work folder, never the work folder itself nor
  the runner's own `_*` folders: the `_tool` cache of `setup-python` and the
  `_actions` cache stay.

## Security model

- The runner runs as a dedicated **standard** account, hidden from the login
  window, not in the `admin` group, with no sudo rights. It never logs in.
- Its home, the runner and the work folder live on **their own APFS volume**
  in the boot container, with a quota (300 GB by default), so CI cannot fill
  the disk. The volume has owners enabled and mode 700.
- The administrator's home and every other volume under `/Volumes` are set to
  mode 700, so the runner account cannot read them. Standard accounts are in
  the `staff` group, so group read access counts too.
- The runner starts at boot as a LaunchDaemon run as that account, wrapped in
  `caffeinate -s` so the Mac stays awake while it runs. No global power
  setting (`pmset`) is changed.
- Only workflows of this repository run there: pushes and pull requests from
  collaborators with write access, never fork pull requests. Treat write
  access to the repository as access to the runner account.
- The registration token is typed into a hidden prompt and passed to the
  runner through its standard input; it never appears in a command line, a
  log or a file other than what the runner itself stores.

## Prerequisites

Everything below is run from an **administrator** account in Terminal. The
values used throughout are:

| Name           | Value                              |
|----------------|------------------------------------|
| Account        | `cosmyx-runner`                    |
| Volume         | `CosmyxRunner` (`/Volumes/CosmyxRunner`) |
| Label          | `cosmyx-macos-arm64`               |
| Runner version | 2.338.2                            |

1. Apple Silicon Mac with macOS 26.
2. Command Line Tools (a full Xcode is not needed):

   ```sh
   xcode-select -p        # must print a path, e.g. /Library/Developer/CommandLineTools
   xcrun notarytool --version && xcrun --find stapler && xcrun --find codesign
   ```

   If `xcode-select -p` fails, run `xcode-select --install` first.
3. Rosetta 2, for the x86_64 cross-build, whose configure checks run x86_64
   test programs:

   ```sh
   softwareupdate --install-rosetta --agree-to-license
   ```

4. Homebrew in `/opt/homebrew`, owned by the administrator, with the build
   tools. The runner account only reads them:

   ```sh
   brew install automake texinfo libtool pkgconf yasm nasm ninja cmake ccache gettext python gh
   ```

   `python` gives the jobs a current `python3`; `gh` is used by the dev
   build's DMG job. Keep them up to date with `brew upgrade` from the
   administrator account, ideally while no job runs.
5. At least 15 GB free on the boot volume: below that, the upstream
   "Free disk space" step tries `sudo` and fails the job.

## Step by step

### 1. Create the volume

```sh
container=$(diskutil info -plist / | plutil -extract APFSContainerReference raw -)
echo "$container"     # e.g. disk3
sudo diskutil apfs addVolume "$container" APFS CosmyxRunner -quota 300g
sudo diskutil enableOwnership /Volumes/CosmyxRunner
```

Change `300g` to give CI another quota.

### 2. Create the runner account

```sh
sudo sysadminctl -addUser cosmyx-runner -fullName "Cosmyx runner" -password - -home /Volumes/CosmyxRunner/home
sudo dscl . create /Users/cosmyx-runner IsHidden 1
dseditgroup -o checkmember -m cosmyx-runner admin    # must say: no cosmyx-runner is NOT a member of admin
```

`-password -` asks for a password: use a long random one and do not keep it,
nobody logs in with it. Do not add the account to "Remote Login" (SSH) or
"Screen Sharing" in System Settings.

Then give it the volume:

```sh
sudo mkdir -p /Volumes/CosmyxRunner/home /Volumes/CosmyxRunner/runner /Volumes/CosmyxRunner/work
sudo chown -R cosmyx-runner:staff /Volumes/CosmyxRunner
sudo chmod 700 /Volumes/CosmyxRunner /Volumes/CosmyxRunner/home /Volumes/CosmyxRunner/runner /Volumes/CosmyxRunner/work
```

### 3. Close the administrator's data to the runner account

List what the runner account can still open, among your home and the
volumes (the boot volume's link and the runner volume are left out):

```sh
for p in "$HOME" /Volumes/*; do
  [ -L "$p" ] && continue
  [ "$p" = /Volumes/CosmyxRunner ] && continue
  if sudo -u cosmyx-runner /bin/test -r "$p" -o -x "$p"; then ls -ld "$p"; fi
done
```

Read the list. For each **local** volume in it (not a Time Machine or system
volume), enable owners and make it yours only:

```sh
sudo diskutil enableOwnership "/Volumes/<name>"
sudo chown "$(id -un)" "/Volumes/<name>"
sudo chmod 700 "/Volumes/<name>"
```

and for your home:

```sh
chmod 700 "$HOME"
```

A network share in the list cannot be closed with `chmod`: unmount it while
the runner is installed, or restrict it on the server. Run the loop again: it
must print nothing. Do not keep anything private in `/Users/Shared` or `/tmp`,
which every account can read.

### 4. Install the runner

Download the pinned release and check its SHA-256 (from the release notes of
[actions/runner v2.338.2](https://github.com/actions/runner/releases/tag/v2.338.2)):

```sh
sudo -u cosmyx-runner -H bash -c '
  set -e
  cd /Volumes/CosmyxRunner/runner
  curl -fsSLO https://github.com/actions/runner/releases/download/v2.338.2/actions-runner-osx-arm64-2.338.2.tar.gz
  echo "25a065af409ffa317ab4d5a3b614dd15fc9c40f2172bc1b35a1b1258e919a388  actions-runner-osx-arm64-2.338.2.tar.gz" | shasum -a 256 -c
  tar xzf actions-runner-osx-arm64-2.338.2.tar.gz
  rm actions-runner-osx-arm64-2.338.2.tar.gz'
```

The runner updates itself when GitHub requires a newer version.

### 5. Register it

Get a registration token: repository Settings → Actions → Runners → "New
self-hosted runner", copy the token after `--token` (valid one hour). Then:

```sh
read -rs RUNNER_TOKEN    # paste the token and press Enter; nothing is shown
printf '%s\n' "$RUNNER_TOKEN" | sudo -u cosmyx-runner -H bash -c '
  cd /Volumes/CosmyxRunner/runner
  read -r ACTIONS_RUNNER_INPUT_TOKEN
  export ACTIONS_RUNNER_INPUT_TOKEN
  ./config.sh --unattended --replace \
    --url https://github.com/Cosmyx/OrcaSlicer \
    --name cosmyx-macos-arm64-1 \
    --labels cosmyx-macos-arm64 \
    --work /Volumes/CosmyxRunner/work'
unset RUNNER_TOKEN
```

The runner reads the token from `ACTIONS_RUNNER_INPUT_TOKEN`, so it is never
on a command line. It gets the default labels `self-hosted`, `macOS` and
`ARM64` plus `cosmyx-macos-arm64`.

### 6. Job environment and cleanup hook

Copy the job hook from a checkout of this repository (before and after every
job it removes leftover signing keychains and mounted disk images, and empties
the job's workspace; see `scripts/cosmyx/mac_runner/job_cleanup.sh`):

```sh
sudo mkdir -p /Volumes/CosmyxRunner/runner/hooks
sudo install -o root -g wheel -m 755 scripts/cosmyx/mac_runner/job_cleanup.sh /Volumes/CosmyxRunner/runner/hooks/job_cleanup.sh
```

The runner runs the installed copy, not the one in the repository: after any
change to the hook, install it again with the same command, from an up-to-date
checkout:

```sh
sudo install -o root -g wheel -m 755 scripts/cosmyx/mac_runner/job_cleanup.sh /Volumes/CosmyxRunner/runner/hooks/job_cleanup.sh
```

Write the runner's `.env` (environment of every job) and `.path` (its PATH):

```sh
sudo -u cosmyx-runner tee /Volumes/CosmyxRunner/runner/.env > /dev/null <<'EOF'
LANG=en_US.UTF-8
HOMEBREW_NO_AUTO_UPDATE=1
HOMEBREW_NO_INSTALL_CLEANUP=1
HOMEBREW_NO_ANALYTICS=1
COSMYX_RUNNER_WORK=/Volumes/CosmyxRunner/work
ACTIONS_RUNNER_HOOK_JOB_STARTED=/Volumes/CosmyxRunner/runner/hooks/job_cleanup.sh
ACTIONS_RUNNER_HOOK_JOB_COMPLETED=/Volumes/CosmyxRunner/runner/hooks/job_cleanup.sh
EOF
echo "/opt/homebrew/bin:/opt/homebrew/sbin:/usr/bin:/bin:/usr/sbin:/sbin" | sudo -u cosmyx-runner tee /Volumes/CosmyxRunner/runner/.path > /dev/null
```

`HOMEBREW_NO_AUTO_UPDATE=1` keeps any `brew` call of a job from trying to
update the administrator's Homebrew, which the runner account cannot write.

### 7. Start it at boot

Create `/Library/LaunchDaemons/com.cosmyx.mac-runner.plist`:

```sh
sudo tee /Library/LaunchDaemons/com.cosmyx.mac-runner.plist > /dev/null <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>com.cosmyx.mac-runner</string>
  <key>UserName</key>
  <string>cosmyx-runner</string>
  <key>GroupName</key>
  <string>staff</string>
  <key>ProgramArguments</key>
  <array>
    <string>/usr/bin/caffeinate</string>
    <string>-s</string>
    <string>/bin/bash</string>
    <string>-c</string>
    <string>/bin/wait4path /Volumes/CosmyxRunner/runner/run.sh &amp;&amp; exec /Volumes/CosmyxRunner/runner/run.sh</string>
  </array>
  <key>WorkingDirectory</key>
  <string>/Volumes/CosmyxRunner/runner</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>HOME</key>
    <string>/Volumes/CosmyxRunner/home</string>
  </dict>
  <key>SessionCreate</key>
  <true/>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <true/>
  <key>ProcessType</key>
  <string>Standard</string>
  <key>StandardOutPath</key>
  <string>/Volumes/CosmyxRunner/runner/launchd.log</string>
  <key>StandardErrorPath</key>
  <string>/Volumes/CosmyxRunner/runner/launchd.log</string>
</dict>
</plist>
EOF
sudo chown root:wheel /Library/LaunchDaemons/com.cosmyx.mac-runner.plist
sudo chmod 644 /Library/LaunchDaemons/com.cosmyx.mac-runner.plist
plutil -lint /Library/LaunchDaemons/com.cosmyx.mac-runner.plist
sudo launchctl bootstrap system /Library/LaunchDaemons/com.cosmyx.mac-runner.plist
```

- `UserName` runs it as the runner account, without anyone logging in.
- `caffeinate -s` keeps the Mac from sleeping while the runner runs (on mains
  power); nothing changes once the daemon stops.
- `wait4path` waits for the runner volume to be mounted at boot.
- `SessionCreate` gives the jobs their own security session, which the
  temporary signing keychain needs.

### 8. Check it

```sh
sudo launchctl print system/com.cosmyx.mac-runner | grep -E 'state|pid'
gh api repos/Cosmyx/OrcaSlicer/actions/runners --jq '.runners[] | [.name, .status, (.labels | map(.name) | join(","))] | @tsv'
diskutil apfs list | grep -A3 CosmyxRunner          # volume and quota
dseditgroup -o checkmember -m cosmyx-runner admin   # must not be a member
```

The runner must be `online`, and the loop of step 3 must print nothing.

### 9. Send the macOS jobs to the Mac

```sh
gh variable set COSMYX_MACOS_RUNNER --repo Cosmyx/OrcaSlicer --body cosmyx-macos-arm64
```

(or Settings → Secrets and variables → Actions → Variables). The next runs
use the Mac. The first build rebuilds the macOS deps once: their cache key
includes the runner label.

## Switching back to GitHub-hosted runners

```sh
gh variable delete COSMYX_MACOS_RUNNER --repo Cosmyx/OrcaSlicer
```

Runs started afterwards use `macos-15` again. Do this before switching the Mac
off for a long time: while the variable is set and the runner is offline,
macOS jobs wait in the queue (up to 24 hours) instead of falling back.

## Switch on/off

These zsh functions, added to the administrator's `~/.zshrc`, switch the Mac
on or off on both sides at once: the repository variable that sends the macOS
jobs to it, and the LaunchDaemon. `cosmyx-runner-off` asks first when the
runner is busy, since stopping it cancels the running job.

```zsh
# Cosmyx self-hosted macOS runner: switch it on or off, both on GitHub and on this Mac.
cosmyx-runner-off() {
  if gh api repos/Cosmyx/OrcaSlicer/actions/runners --jq '.runners[]|select(.name=="cosmyx-macos-arm64-1")|.busy' | grep -q true; then
    echo "The runner is busy with a job; switching off now cancels it." >&2
    read -q "?Switch off anyway? [y/N] " || { echo; return 1; }; echo
  fi
  gh variable delete COSMYX_MACOS_RUNNER --repo Cosmyx/OrcaSlicer   # new macOS jobs go back to GitHub
  sudo launchctl bootout system/com.cosmyx.mac-runner               # stop the service now
  sudo launchctl disable system/com.cosmyx.mac-runner               # and keep it off after a reboot
}
cosmyx-runner-on() {
  sudo launchctl enable system/com.cosmyx.mac-runner
  sudo launchctl bootstrap system /Library/LaunchDaemons/com.cosmyx.mac-runner.plist
  gh variable set COSMYX_MACOS_RUNNER --repo Cosmyx/OrcaSlicer --body cosmyx-macos-arm64
}
cosmyx-runner-status() {
  gh variable list --repo Cosmyx/OrcaSlicer | grep COSMYX_MACOS_RUNNER || echo "variable: off (GitHub-hosted)"
  gh api repos/Cosmyx/OrcaSlicer/actions/runners --jq '.runners[]|"runner: \(.name) \(.status) busy=\(.busy)"'
}
```

`cosmyx-runner-status` shows whether the variable is set and the runner's
state on GitHub.

## Uninstall

1. Switch back (above).
2. Stop the daemon:

   ```sh
   sudo launchctl bootout system/com.cosmyx.mac-runner
   sudo rm /Library/LaunchDaemons/com.cosmyx.mac-runner.plist
   ```

3. Unregister the runner with a removal token (Settings → Actions → Runners →
   the runner → Remove, or
   `gh api -X POST repos/Cosmyx/OrcaSlicer/actions/runners/remove-token --jq .token`):

   ```sh
   read -rs RUNNER_TOKEN
   printf '%s\n' "$RUNNER_TOKEN" | sudo -u cosmyx-runner -H bash -c '
     cd /Volumes/CosmyxRunner/runner
     read -r ACTIONS_RUNNER_INPUT_TOKEN
     export ACTIONS_RUNNER_INPUT_TOKEN
     ./config.sh remove'
   unset RUNNER_TOKEN
   ```

4. Delete the account: `sudo sysadminctl -deleteUser cosmyx-runner`.
5. Only if the CI caches and work folder are no longer wanted, delete the
   volume and everything on it:

   ```sh
   sudo diskutil apfs deleteVolume CosmyxRunner
   ```

The mode 700 set on your home and volumes in step 3 can stay.

## Known limits

- The upstream steps still guarded by `vars.SELF_HOSTED` keep their hosted
  behaviour: builds run with `-j 3`, and "Free disk space" needs 15 GB free on
  the boot volume (step 5 of the prerequisites).
- The workflows `build_optional.yml` (upstream, manual) and `cosmyx-checks.yml`
  (script tests on every OS) are not switched; they stay on hosted runners.
- Stapling on GitHub-hosted runners needs UDP 443 blocked; on the Mac it is
  not, so a network that drops HTTP/3 would make `stapler` fail with Error 68.
