# Own-password renewal on Arch

1. Add a password-only Unix listener to the pinned configd build. Classify inherited listeners explicitly. Accept only the existing JSON verify-password and change-password calls from the login module. Use the kernel peer UID and the normal dispatcher authorization. Keep the general socket restricted. Exercise the allowlist, peer identity, activation and error handling.
2. Route the Arch PAM module's password requests to that fixed listener after it drops privileges. Preserve the current Debian module behavior. Verify local account ownership and successful persistent commits before enabling the shared PAM stack.
3. Package the accepted login model, RPC handler and required configuration hooks for native Arch. Check real configd registration and a persistent startup configuration. Existing accounts and other providers must retain their own credentials and policy.
4. In a disposable VM, create a NuDanOS-managed local fixture account. Verify ordinary-user renewal, file permissions, error propagation, protected administrator access and authenticated login after a clean shutdown and disk-only boot. Publish verified revisions and results.
