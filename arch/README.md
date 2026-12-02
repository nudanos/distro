# Native Arch Linux packages

The first package is `vyatta-util`, which supplies the validators, development headers and `libvyatta-util.so.1` needed by the configuration client. Run the following as an ordinary build user on an Arch x86_64 system with `base-devel` installed.

```sh
cd arch/vyatta-util
makepkg -si
pacman -Qkk vyatta-util
/opt/vyatta/sbin/vyatta-validate-type -q ipv4 192.0.2.1
```

On December 1, 2026, the package built in a native Arch VM. All 60 upstream validation cases passed. Pacman installed version `0.31-1` and reported ownership of the public headers, versioned library and installed validator. The installed validator accepted `192.0.2.1` and rejected `999.0.2.1`. The local test package had SHA-256 `fcddcd138eb7b974c41ff828fcf3f372eeb2c12301530887d9e5be93baab39ca`.

The reference for this port is the accepted Debian image `1.0~20261118.4`. Its signed repository's binary and source indexes are pinned in [candidate-inputs.py](candidate-inputs.py). Run `python candidate-inputs.py DIRECTORY` against its uncompressed `Packages` and `Sources` files to reproduce [the dependency inventory](candidate-inputs.txt). It records candidate runtime dependency expressions and declared build inputs, including external Debian package names. Each Arch recipe selects native providers for the subset it implements. The 32 files in the candidate utility source archive matched the pinned GitHub source in bytes and executable permissions.

`vyatta-cfgclient` builds the C library and the Python and Perl bindings from cfg 1.36. Its upstream archive matches all 167 candidate source files and executable bits. `pam-vyatta-passwd` builds the 2.46 module against the real cfg client. All 107 files from the candidate login source matched its pinned upstream archive.

Clean Arch package CI built and installed all three packages, ran both cfg CppUTest executables and loaded the installed Python, Perl and PAM modules. The run used an Arch userspace on a GitHub-hosted Linux runner. The separate full Arch VM passed six RPC tests, ten autosave tests and all fourteen persistence tests, including the ownership case run as root. [Arch package check](https://github.com/nudanos/distro/actions/runs/46705470917)

## Configuration services

The remaining recipes build `vyatta-cstore`, `lu`, `nudanos-configd-binaries` and `nudanos-configd-service`. The Go recipe checks 27 source archives, generates its XPath parsers and runs the configd, provisiond, notifyd and ephemerad test suites. The service package supplies the private VCI bus, four base YANG modules and systemd units. The YANG service runs inside configd. [Source checksums](nudanos-configd-binaries/sources.tsv) · [Clean package build](https://github.com/nudanos/distro/actions/runs/46716119639)

On a disposable x86_64 Arch installation with all seven packages installed, run these commands to check the boot services and the administrator client. The test asks the private bus to activate provisiond and creates and removes an empty configuration session.

```sh
sudo systemctl enable --now configd.service notifyd.service ephemerad.service
sudo bash arch/test-installed-services.sh
```

The base package grants socket access to root and members of `vyattacfg`. Treat membership as administrative while the full authorization model is pending. On the native VM, upgrading to 2.18-2 created a root-owned socket with mode `0660` in a root-owned directory with mode `0750`, both assigned to `vyattacfg`. The permissions and a working administrator session survived a service restart and a disk-only cold boot on kernel `7.3.6-arch1-2`.

Release 2.18-3 fixes on-demand provider startup. The VCI unit gives Arch's D-Bus launch helper a read-only view of the private service configuration. After a disk-only boot, the VM activated a stopped provisiond on the first request. The test verified the five private names belonged to the expected four systemd processes, the system bus advertised none of the private providers, and all four processes reported zero restarts. Pacman verified the installed dbus and both configd packages. [Activation change](https://github.com/nudanos/distro/commit/b3e390fcdd0c6304490a2b2c6c600314b15f7d18)

On the same VM, `python arch/test-login-models.py POOL` checked six source archives against the reference index and compiled 14 login and access-control modules with native `yangc`. The tally model imports the TACACS model for its lockout constraint. Its dependencies include the interface and network models. The test runs as an ordinary user and stages the models in a temporary directory. [Model test and exact inputs](test-login-models.py)

## Appliance login

The Arch deployment targets the standard console, SSH and password-change services, with central authentication planned. The reference VM accepts SSH keys and runs PAM account and session checks. It disables SSH password and keyboard-interactive authentication. [Appliance login design](../docs/superpowers/specs/2026-12-01-arch-appliance-login-design.md)

On the native VM, the stock `login` and `sshd` PAM service definitions shared a two-attempt lockout across entry points. A reset restored access through both. The `login`, `sshd` and `passwd` account stacks all reported an expired local password. This check invokes Linux-PAM directly.

To reproduce, use a disposable Arch VM with a C compiler, PAM development headers, OpenSSL, and the extracted vyatta-login 2.46 source on its root filesystem. Run from this repository. The runner creates a temporary overlay and uses its own account, tally directory and expiry settings.

```sh
sudo unshare -m --propagation private bash arch/test-appliance-pam.sh /path/to/vyatta-login-2.46
```

### Enrolled local account renewal

On a native x86_64 Arch guest, an enrolled account with only its own group changed its password through the installed `/usr/bin/passwd`. The fixture verified a console login and agreement between the saved configuration, running configuration and local shadow entry. After power-off and a disk-only boot, the old password was rejected and the new password opened a console shell as the enrolled user. The general configd socket directory remained inaccessible to that account.

The tested package set includes `nudanos-configd-service` and `nudanos-configd-binaries` 2.18-4, `nudanos-login-rpc` 2.46-2, `pam-vyatta-passwd` and `nudanos-local-password-model` 2.46-3, and `nudanos-password-store` and `nudanos-password-policy` 1-1. Installing the packages leaves activation to the administrator. Directory-backed accounts and the isolation sandbox are separate acceptance items.

To reproduce, start with a fresh disposable Arch VM with those packages and their dependencies installed, configd enabled at boot, and an independent administrator login. The fixture creates a local account, initializes an empty password store and activates the appliance PAM policy. From this checkout on the guest, run:

```sh
sudo env NUDANOS_DISPOSABLE_ARCH=yes python arch/test-password-appliance.py prepare
sudo env NUDANOS_DISPOSABLE_ARCH=yes python arch/test-password-appliance.py renew
sudo systemctl poweroff
```

Start the same VM from its disk, sign in as the independent administrator and run:

```sh
sudo env NUDANOS_DISPOSABLE_ARCH=yes python arch/test-password-appliance.py postboot
```

### Forced renewal at login

With the enrolled account marked for a password change, the installed console login required renewal before opening a shell. After a disk-only boot, the previous password failed and the replacement worked. The SSH test used the guest's running OpenSSH server over loopback with a pinned host key, public-key authentication and PAM. It disconnected at the new-password prompt. The account remained expired, its saved configuration matched the local password, and a second connection completed renewal using the original credential. After a second cold boot, the key opened a session, the previous password failed at the console and the replacement worked. A separate administrator SSH session retained recovery access through each renewal.

Continue on the same disposable fixture after the ordinary-renewal checks above. Invoke each phase as root with `NUDANOS_DISPOSABLE_ARCH=yes`, using the same `arch/test-password-appliance.py` entry point.

| Phase | When to run |
| --- | --- |
| `expiry-console` | While the enrolled account can still log in with its ordinary renewed password. Power off after the phase passes. |
| `expiry-postboot` | After starting the same disk and waiting for user logins to open. |
| `expiry-ssh` | After the console boot check. Keep an independent administrator connection open. Power off after the phase passes. |
| `expiry-ssh-postboot` | After starting the same disk again. |
