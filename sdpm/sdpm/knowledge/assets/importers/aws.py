# SPDX-License-Identifier: MIT-0
"""AWS Architecture Icons → an ``sdpm-assets/2`` catalog.

The AWS-specific rules live here and nowhere else: which ZIP members are icons, their labels,
categories, types and aliases, and the intended background read from AWS's ``_Dark`` /
``_Light`` file name segments (AWS's For-Dark-BG / For-Light-BG toolkits use them that way).
An icon without a dark / light pair is ``both``: AWS designs its service and resource icons for
both backgrounds and pairs only some of them.

Tags are the AWS category folders an icon sits in (AWS's spelling); group and category icons sit
in none and get no tag. The display name is ``aliases[0]``, made from the file name; the other
aliases come from :data:`AWS_ALIASES`. The manifest's top-level ``attrs`` records the importer
version (``attrs.sdpm.importer``) and the package URL (``attrs.aws.package``).
"""

from __future__ import annotations

import io
import posixpath
import re
import sys
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
from urllib.request import urlopen

from ..manifest import KEY_RE, dump_manifest
from . import write_catalog, write_file

__all__ = [
    "ASSET_PACKAGE_URL", "AWS_ALIASES", "DESCRIPTION", "IMPORTER_VERSION", "AwsPlan", "plan", "install",
    "_classify_type", "_extract_category", "_is_target_entry", "_name_from_filename",
]

ASSET_PACKAGE_URL = "https://d1.awsstatic.com/onedam/marketing-channels/website/aws/en_US/architecture/approved/architecture-icons/Icon-package_01302026.31b40d126ed27079b708594940ad577a86150582.zip"
#: The version of these rules, written to ``attrs.sdpm.importer``; a catalog with another one is re-installed.
IMPORTER_VERSION = 2
DESCRIPTION = "AWS Architecture Icons — official service and resource icons for architecture diagrams"
#: Seconds a stalled connection may stay silent before the download fails (and releases the install lock).
DOWNLOAD_TIMEOUT = 60

AWS_ALIASES: dict[str, list[str]] = {
    "Amazon Simple Queue Service": ["sqs"],
    "Amazon Simple Notification Service": ["sns"],
    "Amazon Simple Email Service": ["ses"],
    "Amazon Simple Storage Service": ["s3"],
    "Amazon Elastic Block Store": ["ebs"],
    "Amazon Elastic File System": ["efs"],
    "Elastic Load Balancing": ["elb"],
    "Amazon Elastic Container Registry": ["ecr"],
    "Amazon Elastic Container Service": ["ecs"],
    "Amazon Elastic Kubernetes Service": ["eks"],
    "Amazon Virtual Private Cloud": ["vpc"],
    "AWS Identity and Access Management": ["iam"],
    "AWS Key Management Service": ["kms"],
    "AWS Certificate Manager": ["acm"],
    "AWS WAF": ["waf"],
    "AWS Systems Manager": ["ssm"],
    "AWS CloudFormation": ["cfn"],
    "AWS Cloud Development Kit": ["cdk"],
    "AWS Command Line Interface": ["cli"],
    "Amazon DynamoDB": ["ddb", "dynamodb"],
    "Amazon Managed Streaming for Apache Kafka": ["msk"],
    "Amazon Managed Workflows for Apache Airflow": ["mwaa"],
    "Amazon EMR": ["emr", "elastic mapreduce"],
    "AWS Lambda": ["lambda"],
}

_CATEGORY_PATTERN = re.compile(r"Architecture-Service-Icons_\d+/Arch_(.+?)/")
_RESOURCE_CATEGORY_PATTERN = re.compile(r"Resource-Icons_\d+/Res_(.+?)/")


def _extract_category(zip_path: str) -> Optional[str]:
    """The AWS category folder of a ZIP path (``-`` / ``_`` as spaces), or None outside one."""
    match = _CATEGORY_PATTERN.search(zip_path)
    if match:
        return match.group(1).replace("-", " ").replace("_", " ")
    match = _RESOURCE_CATEGORY_PATTERN.search(zip_path)
    if match:
        return match.group(1).replace("-", " ").replace("_", " ")
    return None


def _classify_type(filename: str, zip_path: str) -> str:
    """Classify an AWS icon as service, resource, category, group, or general."""
    if "Arch_" in filename:
        return "service"
    if "Res_" in filename:
        return "resource"
    if "Category" in zip_path:
        return "category"
    if "Group" in zip_path:
        return "group"
    return "general"


def _is_target_entry(zip_path: str) -> bool:
    """Return whether a ZIP entry is the desired SVG size variant."""
    if not zip_path.endswith(".svg"):
        return False
    if "Architecture-Group-Icons" in zip_path:
        return "_32" in zip_path
    return "_48" in zip_path


def _name_from_filename(filename: str) -> str:
    """The label of an AWS icon file: no ``Arch_`` / ``Res_``, size or ``Dark`` / ``Light`` parts.

    ``AWS-Cloud_32_Dark.svg`` -> "AWS Cloud", ``Res_Amazon-EC2_Instance_48.svg`` -> "Amazon EC2 Instance".
    """
    stem = filename[:-len(".svg")] if filename.endswith(".svg") else filename
    stem = re.sub(r"^(Arch_|Res_)", "", stem)
    parts = [part for part in (piece.strip() for piece in stem.split("_"))
             if part and re.fullmatch(r"[0-9]+", part) is None and part not in ("Dark", "Light")]
    return " ".join(parts).replace("-", " ")


def _aliases(label: str) -> list[str]:
    """The ``AWS_ALIASES`` of the service ``label`` names or belongs to, in table order, without repeats.

    An entry applies when the label is its name or starts with its name and a space (the
    service's resources are labelled "<Service> <Resource>").
    """
    aliases: list[str] = []
    folded = label.lower()
    for full_name, values in AWS_ALIASES.items():
        name = full_name.lower()
        if folded == name or folded.startswith(name + " "):
            for value in values:
                if value not in aliases:
                    aliases.append(value)
    return aliases


def _background(stem: str, icon_type: str, directory: str, targets: set[str]) -> str:
    """``dark`` / ``light`` from AWS's ``_Dark`` / ``_Light`` segments (case-sensitive), else ``both``.

    A group icon without either segment is the light-background variant when ``<stem>_Dark``
    sits next to it (AWS's For-Light-BG toolkit uses it, the For-Dark-BG one the ``_Dark`` file).
    Every other icon has no pair and is made for both backgrounds (AWS's toolkits say so).
    """
    segments = stem.split("_")
    if "Dark" in segments:
        return "dark"
    if "Light" in segments:
        return "light"
    if icon_type == "group" and posixpath.join(directory, f"{stem}_Dark.svg") in targets:
        return "light"
    return "both"


@dataclass
class AwsPlan:
    """What :func:`install` writes: the manifest, each file's ZIP member, and the skipped members."""

    manifest: dict
    files: dict[str, str] = field(default_factory=dict)   # file name -> ZIP member
    skipped: list[str] = field(default_factory=list)      # ZIP members whose stem is not a valid key


def plan(zip_paths: list[str]) -> AwsPlan:
    """The catalog for the ZIP members ``zip_paths``, taken in ZIP order. No I/O."""
    targets = [
        path for path in zip_paths
        if _is_target_entry(path) and not path.startswith("__MACOSX/")
        and not posixpath.basename(path).startswith("._")
    ]
    target_set = set(targets)
    skipped: list[str] = []
    candidates: dict[str, list[str]] = {}   # file name -> its members, in ZIP order
    for path in targets:
        filename = posixpath.basename(path)
        if KEY_RE.fullmatch(filename.rsplit(".", 1)[0]) is None:
            skipped.append(path)
            continue
        candidates.setdefault(filename, []).append(path)

    items: dict[str, dict] = {}
    files: dict[str, str] = {}
    for filename, members in candidates.items():
        chosen = members[-1]   # the bytes the previous installer left on disk (it overwrote in ZIP order)
        stem = filename.rsplit(".", 1)[0]
        icon_type = _classify_type(filename, chosen)
        label = _name_from_filename(filename)
        tags: list[str] = []
        for member in [chosen, *members[:-1]]:
            category = _extract_category(member)
            if category is not None and category not in tags:
                tags.append(category)
        aliases = [label]
        for alias in _aliases(label):
            if alias not in aliases:
                aliases.append(alias)
        item: dict = {"file": filename, "aliases": aliases}
        if tags:
            item["tags"] = tags
        item["background"] = _background(stem, icon_type, posixpath.dirname(chosen), target_set)
        item["aspectRatio"] = 1
        item["attrs"] = {"aws": {"type": icon_type}}
        items[stem] = item
        files[filename] = chosen

    manifest = dump_manifest(source="aws", items=dict(sorted(items.items())), description=DESCRIPTION,
                             kind="icon", recolor=False,
                             attrs={"sdpm": {"importer": IMPORTER_VERSION}, "aws": {"package": ASSET_PACKAGE_URL}})
    return AwsPlan(manifest=manifest, files=files, skipped=skipped)


def install(destination: Path) -> dict:
    """Download the AWS icon package and write the catalog into ``destination`` (manifest last)."""
    print("Downloading AWS Architecture Icons...", file=sys.stderr)
    print(f"  URL: {ASSET_PACKAGE_URL}", file=sys.stderr)

    response = urlopen(ASSET_PACKAGE_URL, timeout=DOWNLOAD_TIMEOUT)  # nosec B310 - fixed https URL
    zip_data = io.BytesIO(response.read())
    destination = Path(destination)

    with zipfile.ZipFile(zip_data) as archive:
        result = plan([info.filename for info in archive.infolist()])
        if not result.files:
            raise RuntimeError("no icons found in the package")
        for zip_path in result.skipped:
            print(f"WARNING: skipped {zip_path}: not a valid asset key", file=sys.stderr)
        for filename, zip_path in result.files.items():
            write_file(destination, filename, archive.read(zip_path))
    manifest_path = write_catalog(destination, result.manifest)

    count = len(result.manifest["assets"])
    print(f"  Extracted: {count} SVG icons", file=sys.stderr)
    print(f"  Manifest: {manifest_path} ({count} entries)", file=sys.stderr)
    print("  Done!", file=sys.stderr)
    return {"source": "aws", "count": count, "manifest": str(manifest_path)}
