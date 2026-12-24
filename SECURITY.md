# Security Policy

## Supported versions

Anthology is in early development (versions below 1.0.0). Security fixes go into `main` and the
next release; only the newest [release](https://github.com/anthology-music/anthology/releases) is
supported. Older versions receive no fixes: please update.

## Reporting a vulnerability

Please **do not open a public issue** for a vulnerability. Report it privately on GitHub:
[Report a vulnerability](https://github.com/anthology-music/anthology/security/advisories/new)
(repository page → *Security* → *Report a vulnerability*). Only the maintainers see the report.

Helpful details:

- the version or image tag, and how Anthology is installed (Quadlet, Compose, from source);
- the steps to reproduce the problem and what an attacker gains;
- logs or a proof of concept. Remove passwords, tokens and personal data first.

The report is where we discuss the problem, agree on a fix and coordinate the publication. This is
a volunteer project, so there is no guaranteed response time and no bug bounty.

## Scope

This policy covers this repository: the server, the client, the tagger service, the container
images and the deployment files. Please report vulnerabilities in

- **source services** (such as `anthology-source-streamrip`) in their own repositories;
- **third-party components** to their projects, and here only if Anthology uses them in a way that
  makes the problem exploitable.
