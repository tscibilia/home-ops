# kritika replaces konflate and the pr-reviewer action

**Status:** accepted
**Date:** 2026-12-06

[Issue #5111](https://redirect.github.com/tscibilia/home-ops/issues/5111)
evaluated [kritika](https://redirect.github.com/home-operations/kritika) and
recommended holding it. The review bot churn was real: 126 releases in 53 days
to `0.0.126`, a model switch reverted the same day, and the README still calls
the configuration unstable. The decision here is to adopt it anyway and retire
both reviewers it replaces, because one reviewer that renders, reads the
repository and answers in the PR is worth more than two that each do half.

## Decision

- **kritika is the only PR reviewer.** `.github/workflows/pr-reviewer.yaml` and
  its `LiteLLMTeam`/`LiteLLMVirtualKey` are removed, as is the `konflate`
  deployment and its MCP registration. Kritika runs in `kritika-system`, two
  replicas, behind `envoy-external` at `kritika.<domain>`.
- **Models are the existing litellm fleet.** `inkling-2-mini` reviews and
  `inkling-2-small` scores confidence, each on its PrimeIntellect flex tier
  first and its standard tier as the fallback; `voyage-code-4` indexes code.
  One litellm virtual key is scoped to those five models.
- **OpenRouter models route to zero-retention endpoints.** `provider.zdr` is
  set on every OpenRouter-routed model, which excludes endpoints that retain
  prompts. Flex and standard tiers are separate litellm models because kritika
  cannot see which tier served a step and litellm reports no per-call cost, so
  one model has to carry one price.
- **The database lives on `pg-main`**, following ADR-0033 rather than
  kritika's example of a dedicated cluster. `kritika_owner` owns the database
  and runs migrations; `kritika_app` owns nothing and is not a member of the
  owner role, which kritika asserts at startup. Passwords are seeded by ESO and
  pushed to aKeyless, like every other tenant.
- **Runners are sandboxed.** The gVisor system extension and a `gvisor`
  RuntimeClass are committed with this change; kritika's runner pods require
  the runtime class. The extension only takes effect after every node is rolled
  with the new schematic.
- **Auto-approval stays off.** `review.approve` is unset: confidence scores
  are shown, but no bot approval satisfies branch protection. The HelmRelease
  marks the switch to enable it once the reviews have been observed. Main
  keeps moving through a human review.

## Considered options

- **Keep the action as the production reviewer** (issue #5111's recommendation).
  Rejected: it needs a runner, an aKeyless OIDC exchange and 25 hand-tuned
  inputs to do less than kritika does by default, and it cannot answer in a
  thread.
- **Keep konflate for rendered-diff comments.** Rejected: two bots commenting
  on every PR. The local `pr-review` skill renders with `flate` directly, and
  kritika's renovate rule runs `flate` inside the runner.
- **Dedicated CloudNativePG cluster** (kritika's example). Rejected by
  ADR-0033: one more cluster, backup stream and catalog to operate for one
  database.
- **TensorChord vchord-scratch vs the home-operations fork.** Not applicable:
  `pg-main` mounts vchord as a CNPG image-volume extension, so kritika inherits
  the cluster's version instead of pinning its own.
- **kritika's `0.0.x` cadence.** Accepted with a pinned chart tag; Renovate
  proposes bumps like any other chart, and a broken release is reverted by tag.

## Consequences

- A new GitHub App (client ID, private key, webhook secret) and the `/ai/kritika`
  aKeyless item are manual, human steps. Nothing deploys until they exist.
- Rendered-diff evidence becomes model-driven rather than a deterministic
  webhook comment. The renovate rule and the `flate` tool make the model run it;
  nothing guarantees it runs on every PR.
- The `konflate_mcp` server leaves the agent tool list (`.omp`, `.opencode`).
  Local agents render with `mise exec -- flate ...` instead.
- No reviewer remains if kritika fails: the pr-reviewer workflow is deleted, not
  suspended. Restoring it means re-adding the workflow and its litellm key.
- Node rolls are still manual for schematic changes (tuppr ignores them), so the
  gVisor runtime class is inert until that roll happens.

## Trial note (2026-12-08)

Auto-approval is on trial, amending the "Auto-approval stays off" decision
above: `review.approve` is `findings: none` and `risk: medium`. Any open
finding withholds approval, so a review comment parks the pull request until
a later review finds it fixed or someone dismisses it. Remove the `approve`
block from the HelmRelease to end the trial.
