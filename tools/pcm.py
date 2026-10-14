"""The KiCad Plugin and Content Manager package: its metadata and its shape.

PCM is KiCad's own installer, and the only one this project ships. The user
opens *Plugin and Content Manager > Install from File*, picks the zip, and
KiCad copies the payload into its own plugin directory -- so this route
assumes nothing whatsoever about the machine: no PowerShell (whose absence, or
whose execution policy set by a group policy, is what used to stop the
scripted Windows installer before it drew anything), no cmd, no Python
interpreter, no administrator rights, no SmartScreen prompt over an unsigned
executable. KiCad is already there, by definition, or there would be nothing to
install into. It also gives two things a downloaded archive cannot: an
uninstall button and an update notice, both native.

One package covers every machine. Nothing about PCM requires that --
``platforms`` below could name a single OS -- but nothing about the payload
objects to it either: the solver builds are a few megabytes each, they sit side
by side under ``binaries/``, and the plugin already picks the one for the
machine it is running on (``sim/builds.py``). So the user is never asked a
question they would have to know their own OS to answer.

PCM's ``platforms`` are operating systems and nothing finer, so an architecture
never reaches the metadata: the two Linux builds travel as one "linux". That is
the whole reason the payload carries both rather than the package being cut per
machine -- KiCad could not tell the two apart to offer the right one.

The payload is the staged plugin tree (``make_package.stage_payload``), so this
module holds no opinion about what an install is made of -- only where PCM
expects the pieces and what its metadata has to say:

    metadata.json          this module
    plugins/               the payload's *contents* (__init__.py at the top)
    resources/icon.png     64x64, drawn by tools/icons/tabs.py

On install KiCad extracts ``plugins/`` to
``<3rdparty>/plugins/<identifier with dots replaced by underscores>/`` and
imports that directory as a Python module. Two consequences, both already
true of the payload and both worth not breaking: the package is imported under
a name that is *not* its own (so nothing in it may import itself absolutely --
every import inside the plugin is relative), and it must find its
own solver binary relative to ``__file__`` rather than by name
(``sim.simulate.locate`` walks its parents, which is why the binary staged
under ``plugins/binaries/`` is found there).

The schema is v1 (https://go.kicad.org/pcm/schemas/v1) because that is what
KiCad 9 validates against -- it ships no v2 schema at all, so a v2-only field
would be refused by the very version this package names as its minimum.
"""

from __future__ import annotations

import hashlib
import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import install

# Where the archive's three parts go. PCM is strict about this: metadata.json
# sits at the archive *root*, with no wrapping directory around it -- KiCad
# reads the archive itself, so nobody unpacks it into whatever directory they
# happen to be standing in and needs protecting from a scattered tree.
PLUGINS_DIR = "plugins"
RESOURCES_DIR = "resources"
METADATA_NAME = "metadata.json"
ICON_NAME = "icon.png"

# The 64x64 icon PCM shows beside the package (tools/icons/ draws it;
# `make icon` regenerates it). Not part of the payload: it is the store front,
# not something the installed plugin ever reads -- the plugin's own 24x24
# toolbar glyph travels inside the payload as usual.
ICON_SOURCE = install.PROJECT_ROOT / "packaging" / "pcm" / ICON_NAME

SCHEMA = "https://go.kicad.org/pcm/schemas/v1"

# Everything about *which* product this package is -- its identifier, its name
# and the two descriptions PCM shows -- is the product's own manifest, not this
# module's: what belongs here is the format. See plugins/<name>/product.py.
PRODUCT = install.PRODUCT

# From the schema's enum. It has non-commercial values (CC-BY-NC-*) but none
# for a package that is two licences at once, so this names the plugin source
# and the product's DESCRIPTION_FULL carries the bundled binary's terms -- the
# same split the repository's LICENSE and LICENSE-solver.txt make, both of
# which ship inside the payload (install.bundle_licences).
LICENSE = "MIT"

# The lowest KiCad this package will install into. The plugin is written
# against 9.0 (it loads on older ones and warns), and PCM treats this as a hard
# floor, so it is the same number the README states rather than a wish.
KICAD_MIN_VERSION = "9.0"

# stable / testing / development / deprecated. PCM's default filter shows only
# stable, so anything else is invisible until the user goes looking.
STATUS = "stable"


def project_url() -> str:
    """The published repository, read from the product's own manifest so the
    package and the About page can never name different projects."""
    return PRODUCT.GITHUB_URL


def author() -> dict:
    """Who PCM names as the package's author: the account the repository is
    published under, taken from the URL rather than written out again."""
    url = project_url()
    return {"name": url.rstrip("/").split("/")[-2], "contact": {"web": url}}


def metadata(version: str, platforms: list[str]) -> dict:
    """The ``metadata.json`` for one build of one release.

    Note what is *absent*: the ``download_*`` keys. They describe an archive
    sitting on a server and belong only to the copy submitted to a package
    repository -- inside the archive they describe, they would be a hash of
    something that does not exist yet.
    """
    url = project_url()
    return {
        "$schema": SCHEMA,
        "name": PRODUCT.NAME,
        "description": PRODUCT.DESCRIPTION,
        "description_full": PRODUCT.DESCRIPTION_FULL,
        "identifier": PRODUCT.PCM_ID,
        "type": "plugin",
        "author": author(),
        "license": LICENSE,
        "resources": {"homepage": url},
        "versions": [
            {
                "version": version,
                "status": STATUS,
                "kicad_version": KICAD_MIN_VERSION,
                # The OSes whose solver build is actually in this archive --
                # normally all of them, since one add-on serves every machine
                # and the plugin picks its own binary at run time. Stating them
                # is what makes PCM refuse the package on an OS whose solver
                # was left out, instead of installing something that would fail
                # at the first simulation.
                "platforms": platforms,
            }
        ],
    }


def stage(stage_dir: Path, *, version: str, platforms: list[str], payload) -> None:
    """Assemble the PCM archive tree under *stage_dir*.

    *payload* is called with the directory the plugin's contents belong in;
    what it puts there is ``make_package``'s business, not this module's.
    """
    stage_dir.mkdir(parents=True, exist_ok=True)

    payload(stage_dir / PLUGINS_DIR)

    if not ICON_SOURCE.is_file():
        raise SystemExit(
            f"PCM icon not found: {ICON_SOURCE}\nRegenerate it with `make icon`."
        )
    resources = stage_dir / RESOURCES_DIR
    resources.mkdir(exist_ok=True)
    resources.joinpath(ICON_NAME).write_bytes(ICON_SOURCE.read_bytes())

    text = json.dumps(metadata(version, platforms), indent=2, ensure_ascii=False)
    stage_dir.joinpath(METADATA_NAME).write_text(text + "\n", encoding="utf-8")


# --------------------------------------------------------------------------- #
# The repository: the same package, installed from a URL instead of a file.
#
# PCM can also be pointed at a *repository* (Plugin and Content Manager >
# Manage repositories > + > paste a URL), and then the package is listed in
# KiCad like any other, updates itself when a new version is published, and
# nobody downloads a zip by hand. A repository is three static files, which is
# why the public checkout can be one: there is no server, no API, nothing to
# run -- KiCad fetches
#
#     repository.json   this index: where the other two are, and their hashes
#     packages.json     the package list -- one package here, the same
#                       metadata.json the archive carries, plus the download_*
#                       keys that say where the zip is and what it hashes to
#     resources.zip     the 64x64 icons, one directory per package identifier
#
# They are written beside the package they describe (``dist/``) by the same
# `make package` that builds it, and reach the public repository the way the
# package does: tools/publish.py mirrors the assembled tree. That is what fixes
# the URLs below -- a published dist/ is at a known address on a known branch,
# so the index can name its own package before either file exists anywhere but
# here.
# --------------------------------------------------------------------------- #
REPOSITORY_NAME = "repository.json"
PACKAGES_NAME = "packages.json"
RESOURCES_NAME = "resources.zip"

# Where the three files live once published, and the branch they are read
# from: tools/publish.py mirrors the assembled tree into the public checkout,
# so what is ``dist/`` here is ``dist/`` there. raw.githubusercontent.com
# rather than the github.com/.../raw/... form, which answers with a redirect.
PUBLISHED_DIR = "dist"
BRANCH = "main"
RAW_HOST = "https://raw.githubusercontent.com"


def published_url(name: str) -> str:
    """The address of *name* in the public checkout's published directory."""
    return f"{RAW_HOST}/{PRODUCT.REPO}/{BRANCH}/{PUBLISHED_DIR}/{name}"


def repository_url() -> str:
    """What the user pastes into PCM's *Manage repositories*."""
    return published_url(REPOSITORY_NAME)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def stamp(when: float) -> dict:
    """PCM's two ways of saying the same moment. Both are required of every
    entry in the index, and it is the package's own build time throughout --
    so re-publishing an unchanged package rewrites nothing."""
    moment = datetime.fromtimestamp(when, timezone.utc)
    return {
        "update_time_utc": moment.strftime("%Y-%m-%d %H:%M:%S"),
        "update_timestamp": int(when),
    }


def packages(archive: Path) -> dict:
    """``packages.json``: this repository's one package, as the version of its
    metadata that describes a *download*.

    The archive's own ``metadata.json`` is the source -- read back out of the
    zip rather than built a second time here, so the listing and the thing it
    lists cannot disagree about what version this is or where it installs. What
    is added is exactly what only makes sense outside the archive: where it
    can be fetched, what it hashes to, and how big it is on disk afterwards
    (``install_size``, which PCM shows before the download).
    """
    with zipfile.ZipFile(archive) as opened:
        meta = json.loads(opened.read(METADATA_NAME))
        install_size = sum(entry.file_size for entry in opened.infolist())

    package = {key: value for key, value in meta.items() if key != "$schema"}
    package["versions"] = [
        {
            **meta["versions"][0],
            "download_url": published_url(archive.name),
            "download_sha256": sha256(archive),
            "download_size": archive.stat().st_size,
            "install_size": install_size,
        }
    ]
    return {"$schema": SCHEMA, "packages": [package]}


def write_resources(path: Path) -> None:
    """``resources.zip``: the icon PCM draws beside the listing, under a
    directory named for the package identifier -- that name is the only thing
    tying an icon to a package.

    Written with a fixed entry time so the archive is byte-identical for an
    unchanged icon; the index's own timestamps are where the build time is
    said, once.
    """
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        entry = zipfile.ZipInfo(
            f"{PRODUCT.PCM_ID}/{ICON_NAME}", date_time=(1980, 1, 1, 0, 0, 0)
        )
        entry.compress_type = zipfile.ZIP_DEFLATED
        archive.writestr(entry, ICON_SOURCE.read_bytes())


def repository(archive: Path, out_dir: Path) -> Path:
    """Write the three repository files beside *archive* in *out_dir*.

    Returns ``repository.json`` -- the one file whose URL anybody has to know.
    """
    when = archive.stat().st_mtime
    out_dir.mkdir(parents=True, exist_ok=True)

    listing = out_dir / PACKAGES_NAME
    text = json.dumps(packages(archive), indent=2, ensure_ascii=False)
    listing.write_text(text + "\n", encoding="utf-8")

    resources = out_dir / RESOURCES_NAME
    write_resources(resources)

    index = {
        "$schema": SCHEMA,
        "name": PRODUCT.NAME,
        "maintainer": author(),
        "packages": {
            "url": published_url(PACKAGES_NAME),
            "sha256": sha256(listing),
            **stamp(when),
        },
        "resources": {
            "url": published_url(RESOURCES_NAME),
            "sha256": sha256(resources),
            **stamp(when),
        },
    }
    path = out_dir / REPOSITORY_NAME
    path.write_text(
        json.dumps(index, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return path
