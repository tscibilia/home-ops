#!/usr/bin/env python3
"""Report container images whose upstream has moved on where Renovate cannot see it.

Adapted from LukeEvansTech/talos-cluster's check_upstream_drift.py for home-ops: the scan
covers kubernetes/ (HelmRelease values, CNPG clusters, Kustomize-generator scripts) and
docker/ (doco-cd compose files).

Renovate only compares tags of the same shape on the same image path, so it goes quiet when a
project renames its image, changes tag shape (a suffix, a part count, calver to semver), stops
publishing, or archives. This asks each image's upstream GitHub repository instead of its tag
list. Updates that already have an open Renovate PR or a Dependency Dashboard entry are
dropped, so what is left is what Renovate will never raise. A floating tag is only reported
when the manifest pins no digest: `latest@sha256:...` hands Renovate the digest to track.
IGNORE lists deliberate exceptions and QUIET reviewed-stale images; say why. The issue stays
open while any row, watch rows included, remains.

Run locally:  GH_TOKEN=$(gh auth token) python3 .github/scripts/check_upstream_drift.py
Prints a Markdown report. Exits 0 when clean, 10 with findings, 11 when some images could not be
checked (rate limit, network), and 1 if the script itself fails.
"""

from __future__ import annotations

import concurrent.futures as cf
import json
import os
import pathlib
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from email.message import Message

ROOT = pathlib.Path(__file__).resolve().parents[2]
REPO = "tscibilia/home-ops"
STALE_IMAGE_DAYS = 365
# Renovate holds releases 3 days and the review gate can add more; past this it has missed it.
RELEASE_GRACE_DAYS = 21
# A crash exits 1, so report outcomes use their own codes; incomplete means never close the issue.
EXIT_CLEAN, EXIT_FINDINGS, EXIT_INCOMPLETE = 0, 10, 11
# Marks a reason that is only a staleness signal, listed apart from updates Renovate cannot raise.
WATCH = "watch: "

# image (no tag): reason
# Images whose tags we move ourselves, so Renovate raising them would be noise. Drift is still
# checked and reported (a tag that can no longer be pulled, an archived upstream, a moved repo);
# only the "Renovate cannot update this" reasons are excused.
# ghcr.io/home-operations/* is a public org, not ours; kept in the check so a stopped build or
# deprecation there is reported, not excused.
IGNORE = {
    "ghcr.io/tscibilia/akeyless-proxy": "our own image, rebuilt by our pipeline",
    "ghcr.io/tscibilia/ce-transcript-api": "our own image, rebuilt by our pipeline",
    "ghcr.io/tscibilia/ce-transcript-web": "our own image, rebuilt by our pipeline",
    "ghcr.io/tscibilia/greenlight": "our own image, rebuilt by our pipeline",
    "ghcr.io/tscibilia/paseo": "our own image, rebuilt by our pipeline",
    # `server-cuda-bNNNNN` / `server-vulkan-bNNNNN` tracks, versioned by the llamacpp preset.
    "ghcr.io/ggml-org/llama.cpp": "`server` track, versioned by the llamacpp Renovate preset",
}

# image (no tag): reason
# Registries that require credentials for every API call (401 with no anonymous token, or a flat
# 403); the check can ask them nothing, so they are reported as exempt, never as unreachable.
AUTH_ONLY = {
    "cr.fluentbit.io/fluent/fluent-bit": "cr.fluentbit.io answers 403 to anonymous API calls",
}

# image (no tag): upstream `owner/name`, for images whose source label is missing or names a base.
SOURCE = {
    "ghcr.io/deckhouse/prompp": "deckhouse/prompp",
}

# image (no tag): why its age alone is accepted. Excuses only the "image built N days ago" watch
# row, so a new release, an archive or a missing image still reports. Date each review.
QUIET = {
    # PR #1300 replaces Selenium with DrissionPage for shadow-root access; it is still open and
    # no release after v3.5.2 carries it, so the fork is the only image with the fix.
    "mirror.gcr.io/alexfozor/flaresolverr": "2026-12-03: PR #1300 still unmerged; no release includes the shadow-root fix (tracked in #5278)",
    "ghcr.io/jsclayton/prometheus-plex-exporter": "2026-12-03: upstream stopped publishing images in 2024; main/latest still resolve to the pinned digest",
    "ghcr.io/onedr0p/exportarr": "2026-12-03: v2.3.0 is the latest tag",
    "ghcr.io/opspotes/jellyseerr-exporter": "2026-12-03: v1.4.0 is the latest tag; upstream untouched since 2025-02",
    "mirror.gcr.io/rhasspy/wyoming-openwakeword": "2026-12-03: 2.1.0 is the latest release (2025-10-28)",
    "quay.io/poseidon/matchbox": "2026-12-03: v0.11.0 is the latest release; only used by clonenas matchbox",
}

# Comment lines may sit between repository and tag; CNPG clusters name theirs `imageName`.
# kube-prometheus-stack's prompp block splits the reference across registry/repository/tag lines.
PAIR_RE = re.compile(
    r"^\s*(?:registry:\s*\"?([\w./:-]+)\"?\s*\n(?:\s*#.*\n)*\s*)?"
    r"repository:\s*\"?([\w./-]+)\"?\s*\n(?:\s*#.*\n)*\s*tag:\s*\"?([\w.+-]+)"
    r"(?:@sha256:([0-9a-f]{64}))?",
    re.M,
)
# `image:`, CNPG's `imageName:`, and env values such as `SIDECAR_IMAGE:` all deploy an image.
IMAGE_RE = re.compile(
    r"^\s*-?\s*(?:image|imageName|[A-Z_]+_IMAGE):\s*\"?((?:[\w.-]+/)+[\w.-]+):([\w.+-]+)"
    r"(?:@sha256:([0-9a-f]{64}))?",
    re.M,
)
VERSION_RE = re.compile(r"\d+(?:\.\d+)+")
PRERELEASE_RE = re.compile(r"[-.](alpha|beta|rc|pre|dev)\.?\d*", re.I)
AMD64 = {"os": "linux", "architecture": "amd64"}
SHA_RE = re.compile(r"[0-9a-f]{7,40}")
ACCEPT = ", ".join(
    [
        "application/vnd.oci.image.index.v1+json",
        "application/vnd.docker.distribution.manifest.list.v2+json",
        "application/vnd.oci.image.manifest.v1+json",
        "application/vnd.docker.distribution.manifest.v2+json",
    ]
)

class Skip(Exception):
    """The registry could not be asked (rate limit, network); not evidence of drift."""

def image_refs() -> list[tuple[str, str, bool]]:
    """Every distinct (image, tag, digest-pinned) under kubernetes/ and docker/; one image can follow several tracks."""
    refs: dict[tuple[str, str], bool] = {}
    paths = [
        *(ROOT / "kubernetes").rglob("*.yaml"),
        *(ROOT / "kubernetes").rglob("*.sh"),
        *(ROOT / "docker").rglob("*.yaml"),
    ]
    for path in paths:
        for image, tag, pinned in extract(path.read_text(errors="ignore")):
            refs[(image, tag)] = refs.get((image, tag), False) or pinned
    return sorted((image, tag, pinned) for (image, tag), pinned in refs.items())

def extract(text: str) -> list[tuple[str, str, bool]]:
    """(image, tag, digest-pinned) triples declared in one manifest, templated ones dropped."""
    pairs = PAIR_RE.findall(text)
    found = [(f"{reg}/{repo}" if reg else repo, tag, bool(digest)) for reg, repo, tag, digest in pairs]
    found += [(image, tag, bool(digest)) for image, tag, digest in IMAGE_RE.findall(text)]
    # A tag with no digit on an unqualified name is a values key such as `repository: foo`.
    return [(i, t, p) for i, t, p in found if "$" not in i and ("/" in i or re.search(r"\d", t))]

def hub_repo(image: str) -> str | None:
    """Docker Hub `namespace/name`, or None for other registries."""
    # Google's mirror is a Docker Hub pull-through; ask Hub directly so a mirror-side 429
    # does not read as an unreachable image (Renovate aliases it the same way).
    if image.startswith("mirror.gcr.io/"):
        image = image.removeprefix("mirror.gcr.io/")
    first, _, rest = image.partition("/")
    if first == "docker.io":
        image = rest
    elif "." in first or ":" in first:
        return None
    return image if "/" in image else f"library/{image}"

def fetch(url: str, token: str | None = None, method: str = "GET") -> tuple[int, bytes, Message]:
    """Status, body and headers for url; raises Skip when the registry cannot be asked."""
    headers = {"Accept": ACCEPT, **({"Authorization": f"Bearer {token}"} if token else {})}
    request = urllib.request.Request(url, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=30) as res:
            return res.status, res.read(), res.headers
    except urllib.error.HTTPError as err:
        if err.code == 429 or err.code >= 500:
            raise Skip(f"registry answered {err.code}") from err
        return err.code, b"", err.headers
    except (OSError, ValueError) as err:  # network errors and malformed URLs
        raise Skip(type(err).__name__) from err

class Registry:  # pylint: disable=too-few-public-methods  # one call, `get`, is all callers need
    """A Docker Registry v2 repository, authenticated anonymously when it asks."""

    def __init__(self, image: str) -> None:
        host, _, self.path = image.partition("/")
        self.base = f"https://{host}/v2/{self.path}"
        self.token: str | None = None

    def get(self, ref: str, kind: str = "manifests", method: str = "GET") -> tuple[int, bytes]:
        """Status and body of a manifest or blob, fetching an anonymous token on the first 401."""
        status, body, headers = fetch(f"{self.base}/{kind}/{ref}", self.token, method)
        if status == 401 and self.token is None:
            params = dict(re.findall(r'(\w+)="([^"]*)"', headers.get("WWW-Authenticate", "")))
            if "realm" in params:
                query = "&".join(f"{k}={params[k]}" for k in ("service", "scope") if k in params)
                _, auth, _ = fetch(f"{params['realm']}?{query}")
                self.token = json.loads(auth or b"{}").get("token") or ""
                status, body, _ = fetch(f"{self.base}/{kind}/{ref}", self.token, method)
        return status, body

def image_meta(image: str, tag: str) -> dict:
    """Build time and labels for image:tag, or an error when the tag cannot be fetched."""
    hub = hub_repo(image)
    if hub:
        return hub_meta(hub, tag)
    reg = Registry(image)
    status, body = reg.get(tag)
    if status != 200:
        return {"error": f"registry answered {status}"}
    manifest = json.loads(body)
    if "manifests" in manifest:
        listed = manifest["manifests"]
        # The nodes run linux/amd64; a tag without that variant cannot be pulled here at all.
        entries = [m for m in listed if m.get("platform", {}) == {**m.get("platform", {}), **AMD64}]
        if not entries:
            return {"error": "no linux/amd64 image"}
        _, body = reg.get(entries[0]["digest"])
        manifest = json.loads(body or b"{}")
    config = manifest.get("config", {}).get("digest")
    if not config:
        return {"error": "no image config"}
    status, body = reg.get(config, "blobs")
    if status != 200:
        raise Skip(f"config blob answered {status}")
    blob = json.loads(body or b"{}")
    labels = (blob.get("config") or {}).get("Labels") or {}
    return {"created": blob.get("created"), "labels": labels}

def hub_meta(hub: str, tag: str) -> dict:
    """Docker Hub variant of image_meta, spending one counted pull per image."""
    # The Hub API names each platform's digest without touching the anonymous pull limit, so
    # only the single platform manifest read below counts; blob reads never do.
    status, body, _ = fetch(f"https://hub.docker.com/v2/repositories/{hub}/tags/{tag}")
    if status != 200:
        return {"error": f"Docker Hub answered {status}"}
    data = json.loads(body)
    meta = {"created": data.get("tag_last_pushed") or data.get("last_updated"), "labels": {}}
    images = data.get("images") or []
    amd64 = [i for i in images if i.get("os") == "linux" and i.get("architecture") == "amd64"]
    amd64 = [i for i in amd64 if i.get("digest")]
    if images and not amd64:
        return {"error": "no linux/amd64 image"}
    if amd64:
        meta["labels"] = hub_labels(hub, amd64[0]["digest"])
    return meta

def hub_labels(hub: str, digest: str) -> dict:
    """Image config labels for one Docker Hub platform manifest."""
    reg = Registry(f"registry-1.docker.io/{hub}")
    status, body = reg.get(digest)
    if status != 200:
        raise Skip(f"Docker Hub manifest answered {status}")
    config = json.loads(body or b"{}").get("config", {}).get("digest")
    if not config:
        return {}
    status, body = reg.get(config, "blobs")
    if status != 200:
        raise Skip(f"config blob answered {status}")
    return (json.loads(body or b"{}").get("config") or {}).get("Labels") or {}

def tag_exists(image: str, tag: str) -> bool:
    """Whether the registry publishes image:tag."""
    hub = hub_repo(image)
    if hub:
        return fetch(f"https://hub.docker.com/v2/repositories/{hub}/tags/{tag}")[0] == 200
    return Registry(image).get(tag, method="HEAD")[0] == 200

def safe_meta(image: str, tag: str) -> dict:
    """image_meta, with a registry that cannot be asked reported as `skipped`."""
    try:
        return image_meta(image, tag)
    except Skip as why:
        return {"skipped": str(why)}

def same_name(repo_name: str, image: str) -> bool:
    """Whether a repository name and an image name plausibly name the same project."""
    a, b = (re.sub(r"[^a-z0-9]", "", x.lower()) for x in (repo_name, image.split("/")[-1]))
    return bool(a and b) and (a in b or b in a)

def label_repo(meta: dict) -> tuple[str, str] | None:
    """GitHub (owner, name) from the image's source label, or None."""
    label = meta.get("labels", {}).get("org.opencontainers.image.source", "")
    match = re.search(r"github\.com[/:]([\w.-]+)/([\w.-]+?)(?:\.git)?(?:[/#?]|$)", label)
    return (match[1], match[2]) if match else None

def source_repo(image: str, meta: dict) -> str | None:
    """Upstream GitHub `owner/name` from SOURCE, the source label, else a ghcr.io path."""
    if image in SOURCE:
        return SOURCE[image]
    label = label_repo(meta)
    # A label inherited from a base image or a shared build repo names someone else's releases.
    if label and same_name(label[1], image):
        return "/".join(label)
    parts = image.split("/")
    if parts[0] == "ghcr.io" and len(parts) >= 3:
        return f"{parts[1]}/{parts[2]}"
    return None

def graphql(query: str) -> dict:
    """Run a GitHub GraphQL query with GH_TOKEN and return its `data`."""
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query}).encode(),
        headers={"Authorization": f"bearer {os.environ['GH_TOKEN']}"},
    )
    with urllib.request.urlopen(req, timeout=60) as res:
        payload = json.loads(res.read())
    # Rate limits arrive as HTTP 200 with `errors`; only a missing repository is an answer.
    failures = [e for e in payload.get("errors") or [] if e.get("type") != "NOT_FOUND"]
    if failures:
        raise RuntimeError(f"GitHub GraphQL failed: {failures[0].get('message')}")
    return payload.get("data") or {}

def upstream(repos: list[str]) -> dict[str, dict | None]:
    """Name, archived flag and latest release (or tag) per repo, 40 per query; None if not found."""
    out: dict[str, dict | None] = {}
    for start in range(0, len(repos), 40):
        chunk = repos[start : start + 40]
        body = " ".join(
            f'r{n}: repository(owner: "{r.split("/")[0]}", name: "{r.split("/")[1]}") '
            "{ nameWithOwner isArchived latestRelease { tagName publishedAt } "
            f"{LATEST_TAG} }}"
            for n, r in enumerate(chunk)
        )
        data = graphql(f"{{ {body} }}")
        out.update({r: tag_as_release(data.get(f"r{n}")) for n, r in enumerate(chunk)})
    return out

# Newest tags by commit date; annotated tags point at a Tag object, lightweight ones at the commit.
LATEST_TAG = (
    'refs(refPrefix: "refs/tags/", first: 10, orderBy: {field: TAG_COMMIT_DATE, direction: DESC}) '
    "{ nodes { name target { ... on Commit { committedDate } "
    "... on Tag { target { ... on Commit { committedDate } } } } } }"
)

def tag_as_release(repo: dict | None) -> dict | None:
    """Stand the newest stable tag in for latestRelease when a project tags without Releases."""
    if not repo:
        return repo
    nodes = (repo.pop("refs", None) or {}).get("nodes") or []
    nodes = [n for n in nodes if not PRERELEASE_RE.search(n["name"])]
    if repo.get("latestRelease") or not nodes:
        return repo
    target = nodes[0].get("target") or {}
    date = target.get("committedDate") or (target.get("target") or {}).get("committedDate")
    repo["latestRelease"] = {"tagName": nodes[0]["name"], "publishedAt": date}
    return repo

def renovate_pending() -> list[str]:
    """Each open Renovate PR and each pending dashboard line, lowercased."""
    owner, name = REPO.split("/")
    data = graphql(
        f'{{ repository(owner: "{owner}", name: "{name}") {{ '
        "pullRequests(states: OPEN, first: 100) { nodes { title body } } "
        'issues(states: OPEN, first: 5, filterBy: { createdBy: "renovate[bot]" }) '
        "{ nodes { title body } } } }"
    )
    repo = data.get("repository") or {}
    # Group PRs ("Update Prowler group") name their images only in the body's package table.
    prs = [f"{p['title']}\n{p['body']}" for p in repo.get("pullRequests", {}).get("nodes", [])]
    # The Detected Dependencies section names every image, pending or not, so it is cut off.
    issues = repo.get("issues", {}).get("nodes", [])
    dash = [i["body"].split("## Detected")[0] for i in issues if "Dashboard" in i["title"]]
    lines = [line for body in dash for line in body.splitlines()]
    return [chunk.lower() for chunk in prs + lines]

def is_pending(image: str, tag: str, pending: list[str]) -> bool:
    """Whether Renovate already has this image's own tag track in a PR or dashboard entry."""
    # Renovate names the current tag in full (`3.15-alpine ➔ 3.16-alpine`), suffix included.
    name = re.compile(rf"(?<![\w./-]){re.escape(image.lower())}(?![\w./-])")
    exact = re.compile(rf"(?<![\w.-]){re.escape(tag.lower())}(?![\w.-])")
    return any(name.search(chunk) and exact.search(chunk) for chunk in pending)

def version(tag: str) -> tuple[int, ...] | None:
    """First dotted number in tag as a tuple, or None."""
    match = VERSION_RE.search(tag)
    return tuple(int(x) for x in match[0].split(".")) if match else None

def newer(release: str, tag: str) -> bool:
    """Whether release is past tag, counting a stable release past the same-numbered prerelease."""
    rel, cur = version(release), version(tag)
    if not rel or not cur:
        return False
    if padded(rel, cur) != padded(cur, rel):
        return padded(rel, cur) > padded(cur, rel)
    return bool(PRERELEASE_RE.search(tag)) and not PRERELEASE_RE.search(release)

def padded(ver: tuple[int, ...], other: tuple[int, ...]) -> tuple[int, ...]:
    """ver with trailing zeros to other's length, so 2.25 and 2.25.0 compare equal."""
    return ver + (0,) * (len(other) - len(ver))

def calendar(ver: tuple[int, ...]) -> bool:
    """Whether a version is calendar-based (2026.10.1), which never orders against semver."""
    return ver[0] >= 2000

def shape(tag: str) -> str:
    """Digits collapsed, so 1.2.3 and 1.4.0 match but 1.2 and 1.2.3-alpine do not."""
    return re.sub(r"\d+", "9", tag.removeprefix("v"))

def age_days(stamp: str | None, now: datetime) -> int | None:
    """Whole days from an ISO timestamp to now; None when absent or an epoch stamp."""
    # Reproducible builds stamp the epoch, which says nothing about the image's age.
    if not stamp or stamp.startswith("1970"):
        return None
    return (now - datetime.fromisoformat(stamp.replace("Z", "+00:00"))).days

def release_reasons(image: str, tag: str, info: dict, now: datetime) -> list[str]:
    """Why upstream's latest release is newer than tag yet invisible to Renovate or long overdue."""
    reasons = []
    release = info.get("latestRelease")
    current, latest = version(tag), version(release["tagName"]) if release else None
    if release and current and latest and calendar(current) != calendar(latest):
        reasons.append(f"upstream switched version scheme; latest release is {release['tagName']}")
    elif release and current and latest and newer(release["tagName"], tag):
        released = age_days(release["publishedAt"], now) or 0
        # Same version in our tag's own prefix and suffix: Renovate can see it, it may just lag.
        ours = VERSION_RE.sub(".".join(map(str, latest[: len(current)])), tag, count=1)
        same_shape = shape(tag) == shape(release["tagName"])
        # A short track (2.25 against 2.25.1) is its own tag; only a prerelease suffix proves nothing.
        proves = ours != tag or not PRERELEASE_RE.search(tag)
        trackable = same_shape or (proves and shape(ours) == shape(tag) and tag_exists(image, ours))
        if not trackable:
            name = release["tagName"]
            reasons.append(f"upstream {name} is not published as a `{shape(tag)}` tag")
        elif released > RELEASE_GRACE_DAYS and same_shape and not tag_exists(image, ours):
            # oxidized-exporter tagged v1.0.6 and v1.0.7 but both image builds failed.
            reasons.append(f"{WATCH}upstream {release['tagName']} has no `{ours}` image")
        elif released > RELEASE_GRACE_DAYS:
            reasons.append(f"upstream {release['tagName']} released {released} days ago")
    return reasons

def assess(
    image: str,
    tag: str,
    meta: dict,
    source: tuple[str | None, dict | None],
    pinned: bool,
    now: datetime,
) -> list[str]:
    """Reasons Renovate will not move this image; empty when it is fine.

    `source` is the (repository from the image's label, upstream info for it) pair. `pinned`
    says the manifest carries an `@sha256:` digest, which Renovate tracks even on a floating tag.
    """
    if "error" in meta:
        return [f"image cannot be pulled ({meta['error']})"]
    repo, info = source
    reasons = []
    built = age_days(meta.get("created"), now)
    stale = built is not None and built > STALE_IMAGE_DAYS
    if not re.search(r"\d", tag):
        if not pinned:
            reasons.append(f"floating tag `{tag}` has no digest pin, so Renovate cannot compare it")
    elif SHA_RE.fullmatch(tag) and not pinned:
        reasons.append(f"commit tag `{tag}` has no digest pin, so Renovate cannot track it")
    if info:
        release = (info.get("latestRelease") or {}).get("tagName", "")
        # GitHub redirects old renames forever; a move matters once it carries newer releases.
        # An image whose own label names the new repository was always built there (miniflux/v2).
        now_at, built_at = info["nameWithOwner"].lower(), "/".join(label_repo(meta) or ()).lower()
        if repo and now_at not in (repo.lower(), built_at) and newer(release, tag):
            reasons.append(f"repository moved to {info['nameWithOwner']}")
        if info["isArchived"] and stale:
            reasons.append("upstream archived")
        reasons += release_reasons(image, tag, info, now)
    if stale and not reasons and image not in QUIET:
        reasons.append(f"{WATCH}image built {built} days ago")
    return reasons

Ref = tuple[str, str]

def collect() -> tuple[list[Ref], set[Ref], dict[Ref, dict], dict[Ref, str | None], dict, list[str]]:
    """Look up each image: refs, digest-pinned refs, registry metadata, source repos, upstream, pending."""
    declared = [ref for ref in image_refs() if ref[0] not in AUTH_ONLY]
    refs = [(image, tag) for image, tag, _ in declared]
    pinned = {(image, tag) for image, tag, digest in declared if digest}
    with cf.ThreadPoolExecutor(16) as pool:
        metas = dict(zip(refs, pool.map(lambda ref: safe_meta(*ref), refs)))
    repos = {ref: source_repo(ref[0], metas[ref]) for ref in refs}
    info = upstream(sorted({r for r in repos.values() if r}))
    return refs, pinned, metas, repos, info, renovate_pending()

def render(rows: list[str], watch: list[str], skipped: list[tuple[str, str]], checked: int) -> None:
    """Print the Markdown report."""
    print(
        f"Checked {checked} images ({len(IGNORE)} ignored, {len(AUTH_ONLY)} auth-only, "
        f"{len(QUIET)} accepted as quiet, {len(skipped)} unreachable): "
        f"{len(rows)} need action, {len(watch)} to watch.\n"
    )
    sections = (
        ("Updates Renovate will not raise", rows),
        ("Upstream quiet for over a year, or released with no image", watch),
    )
    for title, items in sections:
        if items:
            print(f"### {title}\n\n| Image | Upstream | Why |\n| --- | --- | --- |")
            print("\n".join(items) + "\n")
    if skipped:
        print("\n### Not checked this run\n\n| Image | Why |\n| --- | --- |")
        print("\n".join(f"| `{name}` | {why} |" for name, why in skipped))

def main() -> int:
    """Print the drift report and return an EXIT_* status."""
    refs, pinned, metas, repos, info, pending = collect()
    now = datetime.now(timezone.utc)
    rows: list[str] = []
    watch: list[str] = []
    skipped = [(f"{i}:{t}", meta["skipped"]) for (i, t), meta in metas.items() if "skipped" in meta]
    skipped_names = {name for name, _ in skipped}
    for image, tag in refs:
        if f"{image}:{tag}" in skipped_names:
            continue
        repo = repos[(image, tag)]
        try:
            reasons = assess(image, tag, metas[(image, tag)], (repo, info.get(repo or "")), (image, tag) in pinned, now)
        except Skip as why:
            skipped.append((f"{image}:{tag}", str(why)))
            continue
        if image in IGNORE:
            # An ignore excuses the drift it names; a tag that can no longer be pulled is new.
            reasons = [r for r in reasons if r.startswith("image cannot be pulled")]
        if is_pending(image, tag, pending):
            # A pending update covers release drift, not a tag that can no longer be pulled.
            reasons = [r for r in reasons if r.startswith("image cannot be pulled")]
        if not reasons:
            continue
        why = "; ".join(r.removeprefix(WATCH) for r in reasons)
        row = f"| `{image}:{tag}` | {repo or '?'} | {why} |"
        (watch if reasons[0].startswith(WATCH) else rows).append(row)
    render(rows, watch, skipped, len(refs) - len(skipped))
    if skipped:
        return EXIT_INCOMPLETE
    return EXIT_FINDINGS if rows or watch else EXIT_CLEAN

if __name__ == "__main__":
    sys.exit(main())
