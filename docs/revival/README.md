# NuDanOS revival checkpoint

Debian candidate `1.0~20261118.4` passed stock live login, fresh installation, installed-disk boot and an image upgrade that retained the existing configuration. Both installed systems mounted the GRUB directory from the persistent disk. The checksum and boot-mount fixes are merged. The signed APT upgrade and serial password renewal across a cold boot passed in separate fixtures.

Seven native Arch packages now build. An installed Arch VM ran configd, its private bus and three providers, and completed a client session after a disk-only cold boot. The native login models, PAM policy and isolation sandbox are still in development. [Arch recipes and test evidence](https://github.com/nudanos/distro/tree/revival/native-arch-packages/arch)

- [Current status and merged changes](2026-11-20-status.md)
- [November 18–20 source and test evidence](checkpoints/2026-11-18/README.md)
- [November 17 source backups and historical evidence](checkpoints/2026-11-17/README.md)
- [Historical design correction](2026-11-18-status.md)
