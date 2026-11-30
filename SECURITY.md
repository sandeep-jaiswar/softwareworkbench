# Security Policy

## Supported Versions

Use this section to tell people about which versions of your project are
currently being supported with security updates.

| Version | Supported          |
| ------- | ------------------ |
| 0.1.x   | :white_check_mark: |
| < 0.1   | :x:                |

## Reporting a Vulnerability

Use this section to tell people how to report a vulnerability.

Report vulnerabilities through a private GitHub Security Advisory for this
repository. Do not include secrets or exploit details in a public issue. The
maintainer will acknowledge a report within seven days and will coordinate a
fix and disclosure timeline with the reporter.

SoftwareWorkbench redacts common API-key, token, password, secret, credential,
and authorization fields before event hashing and persistence. Applications
must still avoid placing secrets in goals, facts, tool arguments, or provider
responses.
