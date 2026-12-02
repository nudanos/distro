# Authentication for an Arch-based NuDanOS appliance

## Deployment decision

NuDanOS will integrate with the appliance's standard console and OpenSSH PAM services. The alternative considered was a dedicated NuDanOS login service alongside existing Arch logins. The standard services give operators one account policy across entry points and provide a common place to integrate a future central identity provider.

## Entry points and credential ownership

On the reference Arch VM, `login` includes `system-local-login` and `sshd` includes `system-remote-login`. Both include `system-login`, which includes `system-auth`. The `passwd` service includes `system-auth` directly. Other applications can include these files too. The adapter must verify the effective rules and the services affected before changing a shared file. Activate through an explicit appliance configuration step and preserve administrator edits through upgrades and removal.

Keep SSH transport settings under OpenSSH's control. The reference guest uses public-key authentication with `UsePAM yes`, `PasswordAuthentication no` and `KbdInteractiveAuthentication no`. SSH key acceptance and the PAM account and session checks are distinct stages. Shared account policy must work for key-based SSH too.

For a NuDanOS-managed local account, a password change must reach the existing configd renewal RPC as that account and persist before PAM reports success. An RPC failure must end the change without falling through to a separate local shadow update. The current password module drops supplementary groups before opening the socket. Adding a user to the administrative configuration group is therefore insufficient and would grant excessive access. Implement and test self-service authorization before enabling the module in the live password stack.

Future directory accounts should resolve through the system identity service and use their owning provider for credentials, expiry and password changes. Keep local root recovery available at the console. An explicit provider denial must remain a denial. Provider selection, offline credential caching and directory-to-NuDanOS role mapping remain future decisions.

## Acceptance

- Use the installed console, SSH and passwd service definitions to verify shared failure counts, reset and expiry with an isolated local account.
- Test a real console login and a real SSH session on the appliance, including an expired account and local console recovery. Exercise SSH with the deployment's actual authentication methods.
- Verify a NuDanOS user's password renewal survives immediate cold boot. A persistence failure must reach the caller and other accounts must retain their own authorization boundaries.
- Exercise activation, upgrade, rollback and removal on both stock and administrator-edited PAM files. Check affected services for dangling module references.
- When a central provider is selected, test account lookup, role mapping, revocation, provider outages and recovery independently of local-account renewal.

## Local account expiry results

These checks used disposable disk copies of the native Arch appliance and the accepted Debian-based NuDanOS image `1.0~20261118.4`. Each had a separate recovery administrator. The password changes went through the installed PAM services.

| Check | Native Arch | Debian-based NuDanOS |
| --- | --- | --- |
| Expired console login | The installed `login` program required renewal before opening the enrolled user's shell. | The serial console required renewal before opening the ordinary user's shell. |
| Disk-only boot after console renewal | Previous password rejected, replacement accepted. | Previous password rejected, replacement accepted. The recovery administrator also signed in. |
| Interrupted key-based SSH renewal | Disconnected at the new-password prompt. The account remained expired, the password store still matched the local account and a reconnect accepted the previous credential for renewal. | Disconnected at the confirmation prompt. The target shadow entry and startup configuration remained byte-for-byte unchanged. A reconnect accepted the previous credential for renewal. |
| Completed SSH renewal | Expiry cleared, the key opened a fresh session and only the replacement worked at the console. | Expiry cleared, startup configuration changed, the key opened a fresh session and only the replacement worked at the console. |
| Disk-only boot after SSH renewal | The key worked, the console rejected the superseded password and accepted the replacement, and the administrator opened a configd session. | The key worked, the serial console rejected the superseded password and accepted the replacement, and the independent administrator executed a command as root. |

The Arch fixture connected over loopback to its running OpenSSH server with password and keyboard-interactive SSH authentication disabled. The Debian reference required an interface address and the appliance's SSH service to be enabled through its configuration CLI. Its listener offered public-key and password authentication, with PAM enabled and keyboard-interactive authentication disabled. The test client selected public-key authentication exclusively on both systems. [Arch fixture and reproduction steps](../../../arch/README.md#forced-renewal-at-login)
