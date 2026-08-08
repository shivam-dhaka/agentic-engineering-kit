# Security Policy

## Supported versions

Security fixes are made on the latest released version. Older versions may not receive backports.

## Reporting a vulnerability

Do not publish exploit details in a public issue. Use the repository's private security-advisory reporting channel when available. If that channel is unavailable, open a public issue containing only the words "Security contact requested"; a maintainer will provide a private channel. In the private report, include:

- the affected version or commit;
- the smallest reproduction you can provide safely;
- the expected and observed behavior;
- the likely impact; and
- any suggested mitigation.

Avoid including credentials, personal data, proprietary source code, or unrelated system information. You should receive an acknowledgement within seven days. Disclosure timing will be coordinated after the issue is reproduced and a mitigation is available.

## Installer security model

The installer and uninstaller are dependency-free and operate only within the selected target root. Their ownership manifest uses normalized relative paths and SHA-256 checksums. Both tools fail closed when the manifest is invalid, a destination is a symbolic link, an unowned file conflicts, or an owned file changed after installation.

Optional hooks can execute host-supported behavior and therefore require explicit opt-in. Review hook configuration before enabling it.

The pull-request gate is a local safety check, not a substitute for protected branches. It binds review and acceptance records to the current Git commit and blocks recognized pull-request creation commands when either record is absent or stale. Configure repository-side approval and merge restrictions separately.
