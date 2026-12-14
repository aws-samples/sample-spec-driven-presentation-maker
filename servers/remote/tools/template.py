# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Template listing and analysis via Storage ABC.

Templates are stored in S3 with server-side encryption (SSE-S3).
Public access is blocked at the bucket level. See infra/ CDK stacks for bucket policies.
"""

import json
from typing import Any

from shared.user_library import parse_analysis
from storage import Storage


def list_templates(storage: Storage, user_id: str = "") -> dict[str, Any]:
    """List the templates the user has not hidden (builtin + user).

    Args:
        storage: Storage backend instance.
        user_id: User identifier (for user templates).

    Returns:
        Dict with list of templates (name, source, description, fonts, layout_count).
    """
    templates = []
    builtin_notes = storage.get_builtin_template_notes(user_id) if user_id else {}

    # Builtin templates
    for t in storage.list_templates():
        analysis = {}
        raw = t.get("analysisJson", "")
        if raw and raw != "{}":
            analysis = json.loads(raw) if isinstance(raw, str) else raw
        templates.append({
            "name": t.get("name", ""),
            "source": "builtin",
            "description": builtin_notes.get(t.get("name", ""), t.get("description", "")),
            "fonts": t.get("fonts", {}),
            "layout_count": len(analysis.get("layouts", [])),
        })

    # User templates
    if user_id:
        for t in storage.list_user_templates(user_id):
            analysis = {}
            raw = t.get("analysisJson", "")
            if raw and raw != "{}":
                analysis = json.loads(raw) if isinstance(raw, str) else raw
            templates.append({
                "name": t.get("name", ""),
                "source": "user",
                "description": t.get("description", ""),
                "fonts": t.get("fonts", {}),
                "layout_count": len(analysis.get("layouts", [])),
            })

    from sdpm.knowledge.hidden import drop_hidden

    hidden = storage.get_hidden_builtins(user_id, "templates") if user_id else []
    return {"templates": drop_hidden(templates, hidden)}


def _is_current(analysis: dict) -> bool:
    """True when a cached analysis has every field the core analysis returns today.

    Rows cached before slide_size or the per-layout placeholders existed are re-analyzed.
    """
    return "slide_size" in analysis and all(
        "placeholders" in layout for layout in analysis.get("layouts", [])
    )


def _analyze_bytes(data: bytes) -> dict[str, Any]:
    """Run the core template analysis on .pptx bytes downloaded from S3."""
    import tempfile
    from pathlib import Path

    from sdpm.engine.analyzer import analyze_template as _analyze

    # TemporaryDirectory (not mkdtemp): the server is long-running and the analysis
    # dict holds no file references, so cleanup on exit is safe.
    with tempfile.TemporaryDirectory() as tmpdir:
        tpl_path = Path(tmpdir) / "template.pptx"
        tpl_path.write_bytes(data)
        return _analyze(tpl_path)


def analyze_template(template_name: str, storage: Storage, user_id: str = "") -> dict[str, Any]:
    """Return the template analysis, from the DDB cache when it is current.

    Searches user templates first, then builtin.

    Args:
        template_name: Template name from list_templates.
        storage: Storage backend instance.
        user_id: User identifier (for user template lookup).

    Returns:
        Dict with layouts (each with its placeholders), theme_colors, fonts, slide_size.

    Raises:
        ValueError: If template not found or analysis not available.
    """
    normalized = template_name.removesuffix(".pptx")

    # Check user templates first
    if user_id:
        user_meta = storage.get_user_template_metadata(user_id, normalized)
        if user_meta:
            analysis = parse_analysis(user_meta.get("analysisJson", ""))
            if not _is_current(analysis):
                analysis = _analyze_bytes(storage.download_user_template(user_id, normalized))
            analysis["fonts"] = user_meta.get("fonts", {})
            analysis["templateName"] = template_name
            return analysis

    # Builtin templates
    templates = storage.list_templates()
    tmpl = None
    for t in templates:
        if t.get("name") == normalized:
            tmpl = t
            break
    if not tmpl:
        available = [t.get("name", "") for t in templates]
        if user_id:
            user_names = [t.get("name", "") for t in storage.list_user_templates(user_id)]
            available.extend(user_names)
        raise ValueError(
            f"Template '{template_name}' not found. Available: {', '.join(available)}"
        )

    analysis = parse_analysis(tmpl.get("analysisJson", ""))
    if not _is_current(analysis):
        s3_key = tmpl.get("s3Key", "")
        if s3_key:
            analysis = _analyze_bytes(storage.download_file(key=s3_key))
        elif not analysis:
            raise ValueError(f"Template '{template_name}' has no s3Key.")
    analysis["fonts"] = tmpl.get("fonts", {})
    analysis["templateName"] = template_name
    return analysis

