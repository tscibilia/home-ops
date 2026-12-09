#!/usr/bin/env python3
"""Assert that the exact identifiers in docs/context/ and .agents/skills/ still exist.

Not a prose linter. It checks only claims that name a real thing — a component,
a storage class, a cluster, a probe job, a substitution default, an aKeyless
path, a reference app, a cited heading — because those are the claims that go
silently wrong. Both sides of every comparison are derived from the repo;
nothing is hardcoded here.

A doc sometimes names an identifier on purpose to say it is wrong. Suppress a
single token with an HTML comment anywhere in the file:

    <!-- verify-ignore: akeyless /kubernetes/kopiur -->
"""

from __future__ import annotations

import re
import sys
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONTEXT = ROOT / "docs" / "context"
ADR = ROOT / "docs" / "adr"
COMPONENTS = ROOT / "kubernetes" / "components"
ADD_APP = ROOT / ".agents" / "skills" / "add-app"

CHECKS: list[tuple[str, str, object]] = []


def check(slug: str, description: str):
    def register(fn):
        CHECKS.append((slug, description, fn))
        return fn

    return register


def context_text() -> str:
    return "\n".join(p.read_text() for p in sorted(CONTEXT.glob("*.md")))


@cache
def add_app_text() -> str:
    return "\n".join(p.read_text() for p in sorted(ADD_APP.rglob("*.md")))


def ignored(slug: str, *texts: str) -> set[str]:
    """Suppression tokens for a check, read from docs/context/ unless given text."""
    text = "\n".join(texts) if texts else context_text()
    return set(re.findall(rf"<!--\s*verify-ignore:\s*{slug}\s+(\S+)\s*-->", text))


def heading_exists(filename: str, cited: str) -> bool:
    """A citation may be a heading prefix: `auth` names `### auth — tinyauth forward auth`."""
    text = (CONTEXT / filename).read_text()
    for heading in re.findall(r"^#+ (.+)$", text, re.M):
        if (
            heading[: len(cited)].lower() == cited.lower()
            and heading[len(cited) :][:1] in ("", " ", "—", "–", "/", "(")
        ):
            return True
    return False


def section(filename: str, heading: str) -> str:
    """The text under a heading, up to the next heading of the same level."""
    text = (CONTEXT / filename).read_text()
    match = re.search(rf"^(#+) {re.escape(heading)}\s*$", text, re.M)
    if not match:
        sys.exit(f"{filename}: no heading '{heading}'")
    rest = text[match.end():]
    nxt = re.search(rf"^#{{1,{len(match.group(1))}}} ", rest, re.M)
    return rest[: nxt.start()] if nxt else rest


def yaml_text(*globs: str) -> str:
    out = []
    for pattern in globs:
        for path in ROOT.glob(pattern):
            out.append(path.read_text())
    return "\n".join(out)


def uncommented(text: str) -> str:
    """Drop YAML comment lines — a disabled block is not a live claim."""
    return "\n".join(l for l in text.split("\n") if not l.lstrip().startswith("#"))


@check("components", "components named in docs exist in kubernetes/components/")
def components_exist():
    on_disk = {
        str(k.parent.relative_to(COMPONENTS))
        for k in COMPONENTS.rglob("kustomization.yaml")
        if "kind: Component" in k.read_text()
    }
    table = section("components.md", "Kustomize Components") or context_text()
    named = set(re.findall(r"`([a-z]+(?:/[a-z]+)?)`", table)) & {
        *on_disk, *{f"{d}/{s}" for d in on_disk for s in ("backup", "secret")}
    }
    named |= set(re.findall(r"components/([a-z]+(?:/[a-z]+)?)\b", context_text())) & on_disk

    skip = ignored("components")
    return (
        [f"docs name components/{c}, not on disk" for c in sorted(named - on_disk - skip)]
        + [f"components/{c} exists but no context file mentions it" for c in sorted(on_disk - named - skip)]
    )


@check("storageclass", "storage classes in storage.md are referenced by a manifest")
def storage_classes():
    manifests = yaml_text("kubernetes/**/*.yaml")
    named = re.findall(r"^\| `([a-z0-9-]+)`\s*\|", section("storage.md", "Storage Classes"), re.M)
    skip = ignored("storageclass")
    return [
        f"storage.md lists `{cls}` as a storage class; no manifest mentions it"
        for cls in named if cls not in skip and cls not in manifests
    ]


def cnpg_on_disk() -> set[str]:
    """Cluster names from every CNPG Cluster manifest, wherever it lives.

    Consolidation moves cluster manifests out of `cnpg-system` and beside the
    consumer (`<app>/database/cluster.yaml`), so the directory name is no longer
    the cluster name.
    """
    found = set()
    for manifest in sorted((ROOT / "kubernetes" / "apps").rglob("cluster.yaml")):
        text = manifest.read_text()
        if "postgresql.cnpg.io" not in text or not re.search(r"^kind: Cluster$", text, re.M):
            continue
        match = re.search(r"^metadata:\n  name: (?:&\w+ )?([a-z0-9-]+)$", text, re.M)
        if match:
            found.add(match.group(1))
    return found


def cnpg_in_table() -> set[str]:
    return set(re.findall(r"^\| `([a-z0-9-]+)`\s*\|", section("storage.md", "CNPG (PostgreSQL)"), re.M))


@check("cnpg", "CNPG cluster names in docs exist as Cluster manifests")
def cnpg_clusters():
    named = cnpg_in_table()
    # "cluster" can lead or trail the name: pgsql-cluster, pgcluster-default.
    named |= set(re.findall(r"CNPG_NAME:[^\n#]*?\b([a-z0-9-]*cluster[a-z0-9-]*)\b", context_text()))
    skip = ignored("cnpg")
    return [
        f"docs name CNPG cluster `{c}`, no directory under the CNPG app directories"
        for c in sorted(named - cnpg_on_disk() - skip)
    ]


@check("cnpg-undocumented", "every CNPG cluster on disk is listed in storage.md")
def cnpg_clusters_documented():
    """The reverse of the check above.

    That one only proves a documented cluster exists. It says nothing about a
    cluster that exists and was never written down, which is how
    pgcluster-timescale stayed absent from storage.md from the day it was added.
    """
    skip = ignored("cnpg-undocumented")
    return [
        f"CNPG cluster `{c}` exists in an app directory, not in storage.md's table"
        for c in sorted(cnpg_on_disk() - cnpg_in_table() - skip)
    ]


@check("probe", "zeroscaler probe jobNames in docs exist as Probe CRs")
def probe_jobs():
    defined = set(re.findall(r"jobName:\s*([a-z_]+)", yaml_text("kubernetes/**/probes.yaml")))
    named = set(re.findall(r"`(nfs[a-z_]*probe)`", context_text()))
    named |= set(re.findall(r"ZEROSCALER_JOB_NAME:\s*([a-z_]+)", context_text()))
    skip = ignored("probe")
    return [
        f"docs name probe job `{j}`, no Probe CR declares it"
        for j in sorted(named - defined - skip)
    ]


@check("defaults", "substitution defaults in components.md match the component YAML")
def substitution_defaults():
    on_disk = dict(re.findall(
        r"\$\{([A-Z_]+):=([^}]*)\}", uncommented(yaml_text("kubernetes/components/**/*.yaml"))
    ))
    doc = (CONTEXT / "components.md").read_text()
    skip = ignored("defaults")

    failures = []
    for line in doc.split("\n"):
        row = re.match(r"^\|\s*`\$?\{?([A-Z_]+)\}?`\s*\|\s*`([^`]*)`", line)
        if row and row.group(1) in on_disk and on_disk[row.group(1)] != row.group(2):
            failures.append(
                f"{row.group(1)}: docs say `{row.group(2)}`, component says `{on_disk[row.group(1)]}`"
            )
    mentioned = set(re.findall(r"`\$?\{?([A-Z_]+)\}?`", doc))
    failures += [
        f"{v} has a default in the component YAML but components.md never mentions it"
        for v in sorted(set(on_disk) - mentioned - skip)
    ]
    return failures


@check("akeyless", "aKeyless paths named in docs are referenced by a manifest")
def akeyless_paths():
    referenced = set(re.findall(
        r"(?:key|remoteKey):\s*(/[a-z0-9/_-]+)", yaml_text("kubernetes/**/*.yaml", "docker/**/*.yaml")
    ))
    named = set(re.findall(
        r"`(/(?:kubernetes|database|security|network|observability|cloud-providers)/[a-z0-9/_-]+)`",
        context_text(),
    ))
    skip = ignored("akeyless")
    return [
        f"docs name aKeyless path `{p}`, no manifest reads or writes it"
        for p in sorted(named - referenced - skip)
    ]


@check("skill-apps", "reference apps cited by .agents/skills/add-app exist under kubernetes/apps/")
def skill_apps():
    # Bracketed placeholders (kubernetes/apps/{namespace}/{app}) and shell globs
    # cannot match this class, so only concrete citations are checked.
    text = add_app_text()
    cited = set(re.findall(r"`(kubernetes/apps/[a-z0-9-]+/[a-z0-9-]+)`", text))
    skip = ignored("skill-apps", text)
    return [
        f"skill cites {path}, no ks.yaml there"
        for path in sorted(cited - skip)
        if not (ROOT / path / "ks.yaml").is_file()
    ]


@check("skill-headings", "docs files and docs/context headings cited by .agents/skills/add-app exist")
def skill_headings():
    skip = ignored("skill-headings", add_app_text())
    failures = set()

    for source in sorted(ADD_APP.rglob("*.md")):
        text = source.read_text()
        for cited in set(re.findall(r"`([A-Za-z0-9_./-]+\.md)`", text)):
            # A bare name is relative to the citing file, then to the repo, then to
            # docs/context/ — the skill mixes all three.
            if cited not in skip and not any(
                (base / cited).is_file() for base in (source.parent, ROOT, CONTEXT)
            ):
                failures.add(f"skill cites {cited}, not on disk")

        for name, quoted, bare in re.findall(
            r"`([a-z-]+\.md)`\s*→\s*(?:`([^`]+)`|([^`\n,;.)]+))", text
        ):
            cited = (quoted or bare).strip()
            if not cited or cited in skip or not (CONTEXT / name).is_file():
                continue
            if not heading_exists(name, cited):
                failures.add(f"docs/context/{name}: no heading '{cited}'")

    return sorted(failures)


@check("github-links", "cross-repo GitHub issue and PR links use redirect.github.com")
def github_redirect_links():
    """A github.com issue/PR URL or a bare owner/repo#N opens a cross-reference event.

    Same-repo references are written #N. ADRs are immutable, so they are skipped,
    and so are hidden directories — their notes are scratch, not repo docs.
    """
    failures = []
    for path in sorted(ROOT.rglob("*.md")):
        rel = path.relative_to(ROOT)
        if (
            any(part.startswith(".") for part in rel.parts[:-1])
            or "node_modules" in rel.parts
            or rel.parts[:2] == ("docs", "adr")
        ):
            continue
        for lineno, line in enumerate(path.read_text().splitlines(), 1):
            for match in re.finditer(
                r"https?://(?:www\.)?github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/(?:issues|pull|discussions)/\d+",
                line,
            ):
                if (match.group(1), match.group(2)) != ("tscibilia", "home-ops"):
                    failures.append(
                        f"{rel}:{lineno}: {match.group(0)} — link through redirect.github.com"
                    )
            for match in re.finditer(
                r"(?<!\[)\b([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)#\d+\b(?!\])", line
            ):
                failures.append(
                    f"{rel}:{lineno}: bare {match.group(0)} — write #N or link through redirect.github.com"
                )
    return failures


@check("adr-status", "ADR status is exactly accepted or superseded")
def adr_status():
    allowed = {"accepted", "superseded"}
    failures = []
    for path in sorted(ADR.glob("*.md")):
        match = re.search(r"^\*\*Status:\*\* (.+)$", path.read_text(), re.M)
        if not match:
            failures.append(f"{path.name}: missing **Status:** line")
        elif match.group(1).strip() not in allowed:
            failures.append(f"{path.name}: status {match.group(1).strip()!r}")
    return failures


def main() -> int:
    failures = 0
    for slug, description, fn in CHECKS:
        problems = fn()
        if problems:
            failures += len(problems)
            print(f"FAIL  {description}")
            for problem in problems:
                print(f"        {problem}")
            print(f"        (suppress a deliberate mention with <!-- verify-ignore: {slug} <token> -->)")
        else:
            print(f"ok    {description}")

    if failures:
        print(f"\n{failures} identifier(s) named in docs/context/ no longer resolve.")
        return 1
    print(f"\n{len(CHECKS)} checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
