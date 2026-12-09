"""Checks of the signing actions (decision 0252):
.github/actions/sign-macos, .github/actions/sign-windows and the copy of
upstream's scripts/sign_windows.ps1 that the build installs.

GitHub cannot be run locally, so these read the YAML as text (standard library
only) and pin what a typo would silently break: the secret names, the secrets
check, the cleanup, the pf token, the paths of the scripts the actions call.
The workflow steps that call the actions are checked with the build workflow.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

CI_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = CI_DIR.parents[2]
MAC_ACTION = REPO_ROOT / ".github" / "actions" / "sign-macos" / "action.yml"
WIN_ACTION = REPO_ROOT / ".github" / "actions" / "sign-windows" / "action.yml"
HOOK_COPY = REPO_ROOT / ".github" / "actions" / "sign-windows" / "sign_windows.ps1"
UPSTREAM_SCRIPT = REPO_ROOT / "scripts" / "sign_windows.ps1"
ANCHOR = "$ErrorActionPreference = 'Stop'\n"
HOOK = ("if ($env:COSMYX_SIGN_BACKEND -eq 'azure') { & (Join-Path (Join-Path (Join-Path $PSScriptRoot 'cosmyx') 'ci') "
        "'sign_windows_azure.ps1') @PSBoundParameters; return } # Cosmyx\n")

MAC_SECRETS = {
    "certificate-base64": "BUILD_CERTIFICATE_BASE64",
    "p12-password": "P12_PASSWORD",
    "keychain-password": "KEYCHAIN_PASSWORD",
    "certificate-id": "MACOS_CERTIFICATE_ID",
    "apple-id": "APPLE_DEV_ACCOUNT",
    "app-password": "APP_PWD",
    "team-id": "TEAM_ID",
}
WIN_SECRETS = {
    "endpoint": "AZURE_TRUSTED_SIGNING_ENDPOINT",
    "account": "AZURE_CODE_SIGNING_NAME",
    "certificate-profile": "AZURE_CERT_PROFILE_NAME",
    "client-id": "AZURE_CLIENT_ID",
    "tenant-id": "AZURE_TENANT_ID",
    "subscription-id": "AZURE_SUBSCRIPTION_ID",
}


class MacActionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = MAC_ACTION.read_text(encoding="utf-8")

    def test_inputs_reach_the_secrets_check(self) -> None:
        for name, secret in MAC_SECRETS.items():
            self.assertRegex(self.text, rf"\n  {re.escape(name)}:\n")
            self.assertIn(f"{secret}: ${{{{ inputs.{name} }}}}", self.text)
        names = re.search(r"names=\((.+)\)", self.text).group(1).split()
        self.assertEqual(sorted(names), sorted(MAC_SECRETS.values()))

    def test_none_partial_all(self) -> None:
        self.assertIn('echo "enabled=false" >> "$GITHUB_OUTPUT"', self.text)
        self.assertIn('echo "enabled=true" >> "$GITHUB_OUTPUT"', self.text)
        self.assertIn("::notice::macOS signing is off", self.text)
        self.assertIn("::error::macOS signing needs these secrets too", self.text)
        self.assertIn("value: ${{ steps.settings.outputs.enabled }}", self.text)

    def test_every_later_step_waits_for_the_settings(self) -> None:
        conditions = re.findall(r"^    - name: .+\n(?:      .+\n)*?      if: (.+)$", self.text, re.MULTILINE)
        steps = re.findall(r"^    - name: (.+)$", self.text, re.MULTILINE)
        self.assertEqual(len(conditions), len(steps) - 1)
        for condition in conditions:
            self.assertIn("steps.settings.outputs.enabled == 'true'", condition)

    def test_keychain(self) -> None:
        self.assertIn('keychain="$RUNNER_TEMP/cosmyx-signing.keychain-db"', self.text)
        self.assertIn('security set-keychain-settings -lut 21600 "$keychain"', self.text)
        self.assertIn('-A -t cert -f pkcs12 -k "$keychain"', self.text)
        self.assertIn("security set-key-partition-list -S apple-tool:,apple:,codesign: -s -k \"$KEYCHAIN_PASSWORD\"",
                      self.text)
        self.assertIn("cosmyx-keychains.txt", self.text)
        self.assertIn('"Developer ID Application: ', self.text)

    def test_pf_only_on_hosted_runners_and_released(self) -> None:
        self.assertIn("if: steps.settings.outputs.enabled == 'true' && inputs.self-hosted == ''", self.text)
        self.assertIn("sudo pfctl -E", self.text)
        self.assertIn('sudo pfctl -X "$(cat "$RUNNER_TEMP/cosmyx-pf-token.txt")"', self.text)

    def test_cleanup_always_runs(self) -> None:
        self.assertIn("if: always() && steps.settings.outputs.enabled == 'true'", self.text)
        self.assertIn('security delete-keychain "$keychain"', self.text)

    def test_runs_the_script_isolated_with_secrets_in_env(self) -> None:
        self.assertIn('python3 -I "$GITHUB_WORKSPACE/scripts/cosmyx/ci/macos_signing/cli.py" run', self.text)
        for env, name in (("COSMYX_MAC_SIGN_IDENTITY", "certificate-id"), ("COSMYX_MAC_APPLE_ID", "apple-id"),
                          ("COSMYX_MAC_APP_PASSWORD", "app-password"), ("COSMYX_MAC_TEAM_ID", "team-id")):
            self.assertIn(f"{env}: ${{{{ inputs.{name} }}}}", self.text)

    def test_notary_log_artifact_on_failure(self) -> None:
        self.assertIn("if: failure() && steps.settings.outputs.enabled == 'true'", self.text)
        self.assertIn("name: cosmyx-notary-log-${{ inputs.arch }}-${{ inputs.version }}", self.text)

    def test_arch_and_apps_dir_reach_the_script(self) -> None:
        self.assertRegex(self.text, r"\n  arch:\n(?:    .+\n)*?    default: universal\n")
        self.assertRegex(self.text, r"\n  apps-dir:\n(?:    .+\n)*?    default: ''\n")
        self.assertIn("ARCH: ${{ inputs.arch }}", self.text)
        self.assertIn("APPS_DIR: ${{ inputs.apps-dir }}", self.text)
        self.assertIn('--arch "$ARCH" ${APPS_DIR:+--apps-dir "$APPS_DIR"}', self.text)
        # Inputs reach the shell through env only, never spliced into the script.
        uses = [line.strip() for line in self.text.splitlines()
                if "${{ inputs.arch }}" in line or "${{ inputs.apps-dir }}" in line]
        self.assertEqual(uses, ["ARCH: ${{ inputs.arch }}", "APPS_DIR: ${{ inputs.apps-dir }}",
                                "name: cosmyx-notary-log-${{ inputs.arch }}-${{ inputs.version }}"])

    def test_no_secret_is_echoed(self) -> None:
        for secret in MAC_SECRETS.values():
            self.assertNotRegex(self.text, rf"echo [^\n]*\${secret}")



class WindowsActionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = WIN_ACTION.read_text(encoding="utf-8")

    def test_enabled_output_comes_from_the_settings_step(self) -> None:
        self.assertIn("value: ${{ steps.settings.outputs.enabled }}", self.text)
        self.assertIn("id: settings", self.text)

    def test_settings_step_checks_every_secret(self) -> None:
        for name, secret in WIN_SECRETS.items():
            self.assertIn(f"{secret}: ${{{{ inputs.{name} }}}}", self.text)
            self.assertIn(f"'{secret}'", self.text)

    def test_setup_work_waits_for_the_settings(self) -> None:
        guarded = re.findall(r"if: inputs\.mode == 'setup' && steps\.settings\.outputs\.enabled == 'true'", self.text)
        self.assertEqual(len(guarded), 2)
        self.assertNotRegex(self.text, r"if: inputs\.mode == 'setup'\s*\n")

    def verify_step(self) -> str:
        return self.text.split("- name: Verify Windows signatures", 1)[1]

    def test_verify_finds_the_installer_whatever_its_prefix(self) -> None:
        # The installer is renamed from OrcaSlicer_ to CosmoSlice_ on another branch: the lookup
        # goes through the script, which matches any prefix, never a hard-coded name.
        step = self.verify_step()
        self.assertIn("./scripts/cosmyx/ci/find_windows_installer.ps1 @find", step)
        self.assertNotIn("OrcaSlicer_Windows_Installer", self.text)
        self.assertNotIn("CosmoSlice_Windows_Installer", self.text)
        script = (CI_DIR / "find_windows_installer.ps1").read_text(encoding="utf-8")
        self.assertIn("$Pattern = '*_Windows_Installer_*.exe'", script)

    def test_missing_installer_fails_unless_not_required(self) -> None:
        self.assertRegex(self.text, r"require-installer:\n\s+description: .*\n\s+required: false\n\s+default: 'true'")
        step = self.verify_step()
        self.assertIn("REQUIRE_INSTALLER: ${{ inputs.require-installer }}", step)
        self.assertIn("if ($env:REQUIRE_INSTALLER -ne 'true') { $find.Optional = $true }", step)

    def test_pins_reach_the_script(self) -> None:
        self.assertIn('"COSMYX_SIGN_SUBJECT=$env:SIGN_SUBJECT"', self.text)
        self.assertIn('"COSMYX_SIGN_EKU=$env:SIGN_EKU"', self.text)



class MacActionPathTests(unittest.TestCase):
    def test_the_script_it_runs_exists(self) -> None:
        self.assertTrue((CI_DIR / "macos_signing" / "cli.py").is_file())

    def test_no_old_path_or_workflow(self) -> None:
        text = MAC_ACTION.read_text(encoding="utf-8")
        for old in ("scripts/cosmyx/macos_signing", "wiki/cosmyx/", "build_orca.yml", "cosmyx-sign-macos"):
            self.assertNotIn(old, text)


class WindowsActionPolicyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = WIN_ACTION.read_text(encoding="utf-8")

    def test_setup_requires_the_installed_hook(self) -> None:
        settings = self.text.split("- name: Download Jsign", 1)[0]
        self.assertIn("Select-String -LiteralPath 'scripts/sign_windows.ps1'", settings)
        self.assertIn("COSMYX_SIGN_BACKEND -eq 'azure'", settings)
        self.assertIn("copy .github/actions/sign-windows/sign_windows.ps1 over it", settings)
        # Checked only once the secrets are all set: an unsigned dev build never needs the copy.
        self.assertLess(settings.index("if ($missing)"), settings.index("Select-String"))

    def test_no_profile_validator_and_no_old_paths(self) -> None:
        for old in ("profile_validator", "scripts/cosmyx/find_windows_installer.ps1", "wiki/cosmyx/",
                    "github.workflow"):
            self.assertNotIn(old, self.text)

    def test_called_scripts_exist(self) -> None:
        self.assertTrue((CI_DIR / "find_windows_installer.ps1").is_file())
        self.assertTrue((CI_DIR / "sign_windows_azure.ps1").is_file())


class AzureScriptTokenTests(unittest.TestCase):
    """Every Artifact Signing token is masked before use (no token in a log):
    the first one in the sign-windows action, every renewed one in
    sign_windows_azure.ps1, before it is stored for Jsign."""

    def test_first_token_is_masked_before_use(self) -> None:
        text = WIN_ACTION.read_text(encoding="utf-8")
        mask = text.index('Write-Host "::add-mask::$($fresh.token)"')
        self.assertLess(mask, text.index("$env:COSMYX_SIGN_TOKEN = $fresh.token"))
        self.assertLess(mask, text.index('"COSMYX_SIGN_TOKEN=$($fresh.token)"'))

    def test_renewed_token_is_masked_before_use(self) -> None:
        text = (CI_DIR / "sign_windows_azure.ps1").read_text(encoding="utf-8")
        body = re.search(r"function Update-Token \{(.*?)\n\}", text, re.S)
        self.assertIsNotNone(body, "Update-Token not found")
        body = body.group(1)
        self.assertEqual(body.count("$fresh.token"), 3, "a new use of the renewed token: check it is masked first")
        mask = body.index('Write-Host "::add-mask::$($fresh.token)"')
        self.assertLess(mask, body.index("$env:COSMYX_SIGN_TOKEN = $fresh.token"))


class HookCopyTests(unittest.TestCase):
    """The copy is upstream's scripts/sign_windows.ps1 whole, plus the one
    Cosmyx line after the anchor (decision 0252). When upstream changes the
    file, this fails with the upstream guard until the copy is redone."""

    def setUp(self) -> None:
        self.copy = HOOK_COPY.read_bytes().decode("utf-8")

    def test_copy_is_upstream_plus_the_hook_line(self) -> None:
        # Git stores upstream's file with LF; a Windows checkout may turn it to
        # CRLF (upstream's `* text=auto`), so compare with the stored form.
        upstream = UPSTREAM_SCRIPT.read_bytes().decode("utf-8").replace("\r\n", "\n")
        self.assertEqual(upstream.count(ANCHOR), 1, "the anchor moved upstream: redo the copy")
        self.assertEqual(self.copy, upstream.replace(ANCHOR, ANCHOR + HOOK, 1))

    def test_hook_line_once_right_after_the_anchor(self) -> None:
        self.assertEqual(self.copy.count("COSMYX_SIGN_BACKEND"), 1)
        self.assertIn(ANCHOR + HOOK, self.copy)
        # Before the anchor the parameters are still being bound: the hook must not move up.
        self.assertLess(self.copy.index("param("), self.copy.index(HOOK))

    def test_hook_targets_the_ci_azure_script(self) -> None:
        # Installed over scripts/sign_windows.ps1, $PSScriptRoot is scripts/.
        target = REPO_ROOT / "scripts" / "cosmyx" / "ci" / "sign_windows_azure.ps1"
        self.assertTrue(target.is_file())

    def test_lf_only(self) -> None:
        self.assertNotIn(b"\r", HOOK_COPY.read_bytes())

    def test_upstream_file_is_not_edited(self) -> None:
        self.assertNotIn("COSMYX", UPSTREAM_SCRIPT.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
