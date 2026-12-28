# Security

Ofis is one person's experimental tool. Only the latest version of `main` gets fixes.

## Reporting a problem

Please do not open a public issue for a security problem. Use GitHub's private form instead:
[Report a vulnerability](https://github.com/denizaydogdu/office/security/advisories/new). Only you and the maintainer can
read it. Say what you did, what happened, what you expected, and which commit you ran (`git log -1 --format=%h`). Leave
out real keys, tokens and private file contents.

There is no bounty and no promised answer time.

## What counts

- A web page or another program reaching the office's server on `127.0.0.1` without the page's token.
- Text from a project, a note or a model that the office takes for the owner's words or for its own.
- A job that closes as done although its Check did not pass.
- A key, token or private path that ends up in a note, a log or on the page.

## Known limits

The guard hook and the deny rules are guard rails, not a sandbox: a worker runs as your own user. What they do not stop is
listed under [Privacy and safety](README.md#privacy-and-safety), in [the security document](docs/developer/security.md) and
in [threats and tests](docs/developer/threats.md). A new way around them is still worth a report.
