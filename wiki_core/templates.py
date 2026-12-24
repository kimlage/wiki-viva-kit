from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from wiki_core.config import WikiConfig, freshness_for
from wiki_core.ids import slugify
from wiki_core.kit_files import home_of, with_memory_root
from wiki_core.page_types import PageTypeRegistry

TEMPLATE_VERSION = "1"


@dataclass(frozen=True)
class ResolvedTemplate:
    page_type: str
    template_path: str
    overlay_path: str | None
    template_id: str
    template_version: str
    text: str
    section_contract: dict[str, Any] | None = None


def _override_for(config: WikiConfig, page_type: str) -> dict[str, Any]:
    overrides = config.templates.get("page_type_overrides") or {}
    value = overrides.get(page_type) if isinstance(overrides, dict) else None
    return value if isinstance(value, dict) else {}


def _template_path(config: WikiConfig, registry: PageTypeRegistry, page_type: str) -> str:
    shape = registry.page_types[page_type]
    # Pack templates are immutable installed artifacts. A local overlay or
    # page-type override must never redirect creation outside the verified
    # bundle pinned by wiki.packs.lock.yaml.
    if isinstance(shape.get("experience_pack"), dict):
        return str(shape.get("template") or "")
    override = _override_for(config, page_type)
    if override.get("template"):
        return str(override["template"])
    return str(shape.get("template") or "")


def _overlay_path(config: WikiConfig, page_type: str) -> str | None:
    override = _override_for(config, page_type)
    overlay = override.get("overlay")
    return str(overlay) if overlay else None


def _template_body(raw: str) -> str:
    match = re.search(r"```yaml\n(.*?)\n```\n?(.*)", raw, re.S)
    if match:
        frontmatter = match.group(1).strip()
        if frontmatter.startswith("---"):
            frontmatter = frontmatter[3:].strip()
        if frontmatter.endswith("---"):
            frontmatter = frontmatter[:-3].strip()
        body = match.group(2).strip()
        return f"---\n{frontmatter}\n---\n\n{body}\n"
    return raw


def resolve_template(
    root: Path,
    config: WikiConfig,
    registry: PageTypeRegistry,
    page_type: str,
) -> ResolvedTemplate:
    if page_type not in registry.page_types:
        raise ValueError(f"unknown page_type: {page_type}")
    template_path = _template_path(config, registry, page_type)
    if not template_path or template_path == "none":
        raise ValueError(f"page_type {page_type!r} has no instantiable template")
    shape = registry.page_types[page_type]
    contract_ref = _override_for(config, page_type).get("section_contract", shape.get("section_contract"))
    section_contract = None
    if contract_ref:
        from wiki_core.template_sections import load_section_contract
        if isinstance(shape.get("experience_pack"), dict):
            raise ValueError("section contracts are not supported for immutable installed pack templates")
        section_contract = load_section_contract(root, contract_ref)
    bounded_files = section_contract is not None or page_type == "context_instructions"
    if bounded_files:
        from wiki_core.template_sections import _path
        base_file = _path(root, template_path)
    else:
        base_file = home_of(root, template_path) / template_path
    if not base_file.exists():
        raise FileNotFoundError(template_path)
    shape = registry.page_types[page_type]
    pack = shape.get("experience_pack")
    if isinstance(pack, dict):
        try:
            relative = base_file.relative_to(root)
            base_file.resolve(strict=False).relative_to(root.resolve())
        except ValueError as exc:
            raise ValueError(f"installed pack template escaped repository for {page_type!r}") from exc
        current = root
        has_symlink = False
        for part in relative.parts:
            current = current / part
            if current.is_symlink():
                has_symlink = True
                break
        if not base_file.is_file() or has_symlink:
            raise ValueError(f"installed pack template unavailable for {page_type!r}")
        raw = base_file.read_bytes()
        if (
            len(raw) != pack.get("template_size")
            or hashlib.sha256(raw).hexdigest() != pack.get("template_sha256")
        ):
            raise ValueError(f"installed pack template drift for {page_type!r}")
        overlay_path = None
        template_id = f"{pack.get('id')}:{page_type}"
        template_version = str(pack.get("version") or "")
        text = _template_body(raw.decode("utf-8"))
    else:
        overlay_path = _overlay_path(config, page_type)
        template_id = f"{page_type}-default"
        template_version = TEMPLATE_VERSION
        if bounded_files:
            from wiki_core.template_sections import read_template_file
            text = _template_body(read_template_file(root, template_path))
        else:
            text = _template_body(base_file.read_text(encoding="utf-8"))
        if home_of(root, template_path) != root:
            text = with_memory_root(text, str(config.paths["memory_root"]).strip("/"))
    if overlay_path:
        if bounded_files:
            from wiki_core.template_sections import _path
            overlay_file = _path(root, overlay_path)
        else:
            overlay_file = home_of(root, overlay_path) / overlay_path
        if not overlay_file.exists():
            raise FileNotFoundError(overlay_path)
        if bounded_files:
            from wiki_core.template_sections import read_template_file
            overlay_text = read_template_file(root, overlay_path)
        else:
            overlay_text = overlay_file.read_text(encoding="utf-8")
        text = text.rstrip() + "\n\n" + overlay_text.strip() + "\n"
    if section_contract is not None:
        from wiki_core.template_sections import compose_sections
        text = compose_sections(text, section_contract)
        template_id = section_contract["template_id"]
        template_version = section_contract["template_version"]
    return ResolvedTemplate(
        page_type=page_type,
        template_path=template_path,
        overlay_path=overlay_path,
        template_id=template_id,
        template_version=template_version,
        text=text,
        section_contract=section_contract,
    )


def instantiate_template(
    resolved: ResolvedTemplate,
    *,
    title: str,
    context: str,
    config: WikiConfig,
    today: dt.date | None = None,
    moc_parent: str | None = None,
) -> str:
    today = today or dt.date.today()
    page_id = f"{resolved.page_type}-{slugify(title)}"
    replacements = {
        "page_id": page_id,
        "page_type": resolved.page_type,
        "title": title,
        "context": context,
        # Core templates historically used this placeholder without a matching
        # renderer value.  Besides leaking template syntax into new pages,
        # ``owner: {{owner_id}}`` is not valid YAML and makes every nested
        # frontmatter object disappear when the canonical parser fails closed.
        # The configured owner label is the only portable owner identity
        # available at creation time; slugging it keeps the scalar YAML-safe.
        "owner_id": slugify(config.owner_label),
        "updated_at": today.isoformat(),
        "stale_after_days": str(freshness_for(context, resolved.page_type, config)),
        "template_id": resolved.template_id,
        "template_version": resolved.template_version,
    }
    def scalar(value: str) -> str:
        try:
            parsed = yaml.safe_load(value)
        except yaml.YAMLError:
            parsed = None
        return value if parsed == value and "\n" not in value and "\r" not in value else json.dumps(value, ensure_ascii=False)

    quoted_keys = {"title", "context"}
    if resolved.section_contract is not None:
        quoted_keys.update({"template_id", "template_version"})
    scalar_values = {key: scalar(value) if key in quoted_keys else value
                     for key, value in replacements.items()}
    if moc_parent is not None:
        # Keep braces in the supplied reference literal during template interpolation.
        scalar_values["moc_parent"] = json.dumps(moc_parent, ensure_ascii=False).replace("{", r"\u007b")
    text = resolved.text
    lines = text.splitlines()
    if lines and lines[0] == "---":
        try:
            end = lines[1:].index("---") + 1
        except ValueError:
            end = -1
        if end > 0:
            body = lines[end:]
            fm = []
            present = set()
            for line in lines[:end]:
                name, separator, _ = line.partition(":")
                key = name.strip()
                # The navigation parent is a top-level field.
                if not separator or (key == "moc_parent" and name != name.lstrip()):
                    fm.append(line)
                    continue
                present.add(key)
                fm.append(f"{key}: {scalar_values[key]}" if key in scalar_values else line)
            additions = []
            for key, value in scalar_values.items():
                if key not in present:
                    additions.append(f"{key}: {value}")
            if "template_ref" not in present:
                additions.append(f"template_ref: {resolved.template_path}")
            if resolved.overlay_path and "template_overlay" not in present:
                additions.append(f"template_overlay: {resolved.overlay_path}")
            lines = [*fm, *additions, *body]
            text = "\n".join(lines) + "\n"
    for key, value in replacements.items():
        text = text.replace(f"{{{{{key}}}}}", value)
    return text


def default_output_path(registry: PageTypeRegistry, page_type: str, title: str) -> str:
    shape = registry.page_types[page_type]
    dirs = shape.get("allowed_dirs") or []
    if not dirs:
        raise ValueError(f"page_type {page_type!r} has no allowed_dirs")
    return f"{str(dirs[0]).rstrip('/')}/{slugify(title)}.md"
