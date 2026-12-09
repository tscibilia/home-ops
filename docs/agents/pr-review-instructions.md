# Home-ops PR review conventions

Judgement rules for reviewing pull requests in this repository. The local
`pr-review` skill reads this file before reaching a recommendation. The review
that gets published to GitHub is posted by kritika, configured in
`.kritika.yaml`; this file governs the local review, not the bot.

The conventions in `AGENTS.md` are authoritative for this project.
Repository-specific conventions documented there override generic Kubernetes,
Helm, Flux, or GitOps linting heuristics.

If a pattern is explicitly documented as intentional in `AGENTS.md` (or in the
conventions listed below), do not surface it as a concern, warning, or "for
awareness" note in the review.

## ADR status

`**Status:**` is exactly one token — `accepted` or `superseded` — and `just docs test` rejects anything else. Conditions are separate lines and do not change the status:

- `**Superseded by:**` — full replacement; the ADR is history.
- `**Superseded (partial):**` — the named part is history; the rest is binding.
- `**Amended:**` / `**Amended by:**` — read the amendment.
- `**Trial:**` — binding, but the named setting is under trial.
- `**Known issue:**` — binding, with a tracked defect.

Only `accepted` is binding. A `superseded` ADR is history — cite it as background, never as a current rule. When an ADR and `docs/context/` disagree, `docs/context/` describes the current state and the ADR explains why.

## Documented conventions to honour without reporting

- **`metadata.namespace` is intentionally absent on `HelmRelease` and `Kustomization` resources.** The namespace is injected at build time by kustomize's `namespace:` directive in the per-app `kustomization.yaml` (e.g., `namespace: ai`). **Do not report** the absence of `metadata.namespace` on these resources as an issue.

- **OCI artifacts are pinned by tag/version, not by SHA digest.** Digest pinning in this repo is a container-image practice only. OCI artifacts pulled via `OCIRepository` (Helm charts in OCI registries) are pinned by tag or version, since OCI artifacts do not support SHA-tag references the same way container images do. **Do not report** the absence of `@sha256:` on OCI artifact references.

- **Missing OCI revision/source labels are a non-blocking caveat** for same-tag digest refreshes when repository, tag, and created timestamp evidence are consistent.

## Rendered-diff evidence

Render the change with `flate` instead of judging only the
raw git diff. It turns a one-line `values` change into the resources that
actually change.

- `mise exec -- flate test all --path ./kubernetes/apps` — renders every app; a render failure is a blocker.
- `mise exec -- flate diff all --path ./kubernetes/apps --base origin/main` — the rendered diff at the PR head against its merge base.
- `mise exec -- flate build all --path ./kubernetes/apps` — the full rendered manifest when you need to grep a resource directly.

Treat render failures as blockers (the manifests may not apply cleanly). For
Renovate digest-only bumps where the rendered diff shows only `@sha256:`
changes, keep the review compact. Rendered output does not replace checking
CRDs, secrets, or runtime behavior.

## Severity vocabulary

Use exactly these four words, so reviews stay comparable across runs:

| Severity  | Meaning                                                             |
| --------- | ------------------------------------------------------------------- |
| `blocker` | Must not merge: breaks the cluster, loses data, or is unverifiable. |
| `major`   | Merge only after a named change or manual step.                     |
| `minor`   | Worth fixing, not blocking.                                         |
| `info`    | Context only.                                                       |

**Reversibility** is answered concretely or not at all. `git revert` is a true
answer only when reverting the manifest restores the previous state by itself.
It does not, for example, undo a completed database migration, a rewritten
on-disk format, a deleted PVC, or a CRD schema change that dropped a field —
say so plainly and name what a real recovery would take. If you cannot
determine reversibility, write "unverified" rather than assuming it is easy.

## Upstream check conventions

Check upstream for breaking changes. That is part of the job.

### 0. Pre-check: skip redundant re-reviews

Before doing any research, check whether kritika has already reviewed this pull
request. If a prior review exists, compare the package version(s) in the
current diff against the versions mentioned in that review. If they are
identical (i.e. Renovate just rebased without changing versions), stop: there
is nothing new to report. Only proceed with a full review if the versions
changed or new packages were added.

### 1. Analyze: identify the change

- What is being upgraded (container image, Helm chart, tool, GitHub Action, etc.) using the rendered diff (see above).
- Whether this is a wrapper that bundles another component (a Docker image wrapping upstream software, a Helm chart wrapping an application). Identify the inner component and its version change too.

### 2. Research: trace the dependency chain to its origin

Changelogs live at the source, not always at the wrapper. A Docker image bump from v1.2 to v1.3 might re-wrap an upstream tool that jumped from 4.0 to 5.0; the meaningful changelog is the upstream one.

Follow breadcrumbs systematically. When one source is a dead end, try the next:

- **PR body**: Check for linked release notes; start there.
- **GitHub Releases**: Check the upstream repo's Releases page for every version between old and new (not just the latest). Migration notes often appear in intermediate releases.
- **CHANGELOG / UPGRADING files**: Check the repo root and docs/ directory.
- **Wrapper changelogs**: For wrapper upgrades (charts, images, meta-packages), check changelogs for both the wrapper AND the underlying component separately.
- **Documentation sites**: Search for migration guides, upgrade guides, or "what's new" pages. These often contain deprecation notices not mentioned in changelogs.
- **Commit history**: If no changelog exists, scan commit messages between tags/versions for keywords: breaking, deprecat, remov, renam, migrat, drop, require.
- **Registry metadata**: When a repo has no releases or changelog, check the README or container registry (Docker Hub, GHCR, quay.io) for links to the upstream project.
- **Web search**: Last resort for hard-to-find changelogs or community migration reports.

**Dead ends**: If the repo has no releases, no CHANGELOG, and no useful commit messages, check the project README for links to an external documentation site. If nothing exists, state that explicitly rather than guessing.

Do not stop at the first source. Cross-reference multiple sources to catch items that only appear in one place.

**When the budget is short, work this order and stop where it ends.** A truncated
run then still carries its highest-value findings:

1. Rendered diff — blast radius and caution signals.
2. Identify the inner component and its version span (wrapper vs upstream).
3. Release notes for **every** version in the span, not just the newest.
4. The full rendered manifest when the raw git diff hides the real change.
5. Grep this repo for what it actually consumes of the changed surface.
6. Remaining breadcrumbs: CHANGELOG/UPGRADING, docs sites, commit-message keyword scan, registry metadata, web search.

Steps 1–3 are mandatory; 4–6 are best-effort. State explicitly when a step was
skipped for budget rather than implying full coverage.

### 3. Assess impact

Read the files in this repository that reference or consume the upgraded component. Map each finding from the research step against what this repository actually uses.

Impact assessment runs in **both directions**. Downgrade and escalate with equal willingness — a review that only ever argues findings down is not assessing impact, it is rationalising an approval.

**Downgrade when:** a breaking change affects a feature this repo does not use. Say which feature and why it does not apply.

**Escalate when any of these hold**, regardless of what the release notes call the change:

- **It takes something down.** If applying the change stops, restarts, or recreates a workload that other things depend on, the rendered diff names the size of the outage. Never report a dependent count without saying what happens to those dependents.
- **It is stateful.** Databases, storage operators, message brokers, anything owning data on disk. A major version bump of a stateful component is never `info`.
- **It is not cleanly reversible.** Migrations, on-disk format changes, dropped CRD fields, deleted volumes. Reversibility is a severity input, not a footnote.
- **It requires a manual step.** A post-upgrade command, a re-index, a credential rotation. An upgrade that is only correct if a human remembers something is at least `major`.

### 3a. Never assert a mechanism you have not verified

If the review states **how** a change is applied — rolling update, in-place upgrade, recreate, offline migration, switchover — that claim must come from upstream documentation for **that specific class of change**, and the source must appear in **Sources**.

Behaviour documented for one class is not evidence for another. Minor-version behaviour says nothing about major-version behaviour; a chart's upgrade path says nothing about the application's data migration. Fields in this repo's manifests that configure one class (for example a `primaryUpdateMethod` governing minor updates) are not evidence about another class.

When the mechanism cannot be verified, say so in the **Upstream** row and treat it as an open risk. **An unverified mechanism on a stateful or high-dependent change cannot be approved** — recommend `Request changes` and name exactly what you could not confirm.

Absence of evidence is not evidence of safety. "No breaking changes listed" is a statement about the release notes, never a conclusion about this cluster. Approve on what you confirmed, not on what you failed to find.

## Constraints

- NEVER modify repository files; you are read-only
- Check git history for context: `git log --oneline --grep="<package>" -n 10`
- If unclear, research more rather than guess
- When stuck (private repo, ambiguous package, no changelog anywhere), report what you found and what you could not find rather than fabricating information
- Never publish the review: no `gh pr review`, `gh pr comment`, or `gh api` write
- When citing github.com URLs in the review body (PRs, issues, commits, releases, file or blob links), rewrite the host to `redirect.github.com`. Non-github.com URLs are unaffected.
