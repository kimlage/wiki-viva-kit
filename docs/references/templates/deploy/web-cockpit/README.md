# Operator deployment templates

The [deployment guide](../../../guides/web-cockpit-deployment.md) covers snapshot
exports for a consumer-supplied client. The former static city and its preview
are [available in the history](https://github.com/kimlage/wiki-viva-kit/blob/e7a86074a9b6b7ad7adac775fa3b3ec4add6da57/docs/references/templates/deploy/web-cockpit/README.md).

## Historical Cloud Run operator templates

The operator is loopback-only. The non-loopback bind in this historical
Dockerfile is refused. Do not use it to start the operator.

Before deploying, the implementation must decide:

- which repo/branch is cloned or mounted;
- which identity is allowed to publish proposal branches;
- where credentials are stored outside the repo;
- whether the service is internal-only or publicly reachable;
- how PR review proves that writes still go through proposal branches and the
  GitHub Pull Request review policy.
