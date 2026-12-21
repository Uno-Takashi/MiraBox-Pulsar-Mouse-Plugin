# Security policy

Please report a security problem privately through
[GitHub's private vulnerability reporting](https://github.com/Uno-Takashi/Mirabox-Pulsar-Mouse-Controller-Plugin/security/advisories/new)
instead of a public issue. Expect a first answer within a week.

The plugin runs locally, opens no network ports (it connects only to Stream Dock's local WebSocket) and talks
only to Pulsar dongles and cabled Pulsar mice. Release builds are made by GitHub Actions from tagged commits; each release lists
the SHA-256 of its zip.
