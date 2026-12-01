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

The Arch configd service, PAM integration and sandbox still require native package and system tests.

`vyatta-cfgclient` builds the C library and the Python and Perl bindings from cfg 1.36. Its upstream archive matches all 167 candidate source files and executable bits. `pam-vyatta-passwd` builds the 2.46 module against the real cfg client. All 107 files from the candidate login source matched its pinned upstream archive.

Clean Arch package CI built and installed all three packages, ran both cfg CppUTest executables and loaded the installed Python, Perl and PAM modules. The run used an Arch userspace on a GitHub-hosted Linux runner. The separate full Arch VM passed six RPC tests, ten autosave tests and all fourteen persistence tests, including the ownership case run as root. [Arch package check](https://github.com/nudanos/distro/actions/runs/46705470917)
