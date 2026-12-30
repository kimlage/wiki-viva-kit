"""Project guides for the Desk, read on demand from the caller's approved revision.

The folder, configuration and day must describe the same revision. No Git, network,
or general page reads. Only designated guide pages supply short display labels.
"""

from __future__ import annotations

import os
import re
from collections import Counter, defaultdict
from pathlib import Path

import yaml

from wiki_core.config import WikiConfig
from wiki_core.detectors.secrets import scan_secrets
from wiki_core.frontmatter import parse_yaml_block
from wiki_core.project_looks import project_id as key_of
from wiki_core.repository_reader import canonical_path
from wiki_core.today_dates import normalized
from wiki_core.traversal import require_wiki_path
from wiki_core.validation import UniqueLoader

_LABELS = {
    "en": ("General", "Guide", "Rules", "Tools", "Processes", "Index", "Context", "Source"),
    "es": ("General", "Guía", "Reglas", "Herramientas", "Procesos", "Índice", "Contexto", "Fuente"),
    "pt": ("Geral", "Guia", "Regras", "Ferramentas", "Processos", "Índice", "Contexto", "Fonte"),
}
_PROCESSES = ("processes", "processos", "procesos", "procedures", "procedimentos", "procedimientos")
_CATALOGS = {"rules", "skills", *_PROCESSES}
_GROUPS = {
    "rules": ("rules", "regras", "reglas"),
    "tools": ("skills", "tools", "ferramentas", "herramientas", "habilidades"),
    "processes": (*_PROCESSES, "guides", "guias", "guías"),
}
_LIMIT = 65536
_GUIDES = {"AGENTS.md", "context.yaml", "index.md"} | {
    f"{key}.md" for keys in _GROUPS.values() for key in keys
}


def _clean(value: object) -> bool:
    return (isinstance(value, str) and 0 < len(value) <= 512
            and re.fullmatch(r"[\w. /()&–—-]+", value) is not None
            and not re.search(r"\d{9}|(?:^|[ /])(?:bearer|password|token|senha|secret)\b", value, re.I)
            and not scan_secrets(value))


def _name(slug: str) -> str:
    text = slug.replace("-", " ").replace("_", " ").strip()
    return text[:1].upper() + text[1:]


def _file(root: Path, relative: str) -> Path | None:
    if _clean(relative):
        try:
            path = require_wiki_path(root, relative)
            if path.is_file():
                return path
        except (OSError, ValueError):
            pass
    return None


def _header(path: Path) -> dict:
    """Only a bounded YAML header, or the bounded manifest itself. Reject ambiguous keys."""
    try:
        with path.open("rb") as stream:
            if path.name == "context.yaml":
                data = stream.read(_LIMIT + 1)
            else:
                if stream.readline(6).rstrip(b"\r\n") != b"---":
                    return {}
                data = bytearray()
                while len(data) <= _LIMIT:
                    line = stream.readline(_LIMIT + 1 - len(data))
                    if not line:
                        return {}
                    if line.rstrip(b"\r\n") == b"---":
                        break
                    data.extend(line)
            if len(data) > _LIMIT:
                return {}
            text = bytes(data).decode("utf-8")
            if path.name == "context.yaml":
                values = yaml.load(text, Loader=UniqueLoader)
            else:
                keys = re.findall(r"^(context|contexto|page_type|page_id):", text, re.M)
                if len(set(keys)) != len(keys):
                    return {}
                values = parse_yaml_block(text)
            return values if isinstance(values, dict) else {}
    except (OSError, ValueError, TypeError, RecursionError, yaml.YAMLError):
        return {}


def _links(day: dict, project: str) -> tuple[set[str], set[str]]:
    """List items can live in an unrelated daily list. Only their action has an owner."""
    contexts, sources = set(), set()
    for group in ("items", "work", "sources"):
        for row in day.get(group, ()):
            if row.get("project_id") != project:
                continue
            if group == "sources":
                if _clean(row.get("page_id")):
                    sources.add(row["page_id"])
            elif (group == "work" or row.get("action")) and _clean(row.get("context")):
                contexts.add(row["context"])
    return contexts, sources


def _pages(base: Path, skip: set[str]):
    """Only Markdown and manifests. Prune whole collections before inspecting their files."""
    pending = [base]
    while pending:
        folder = pending.pop()
        with os.scandir(folder) as stream:
            entries = sorted(stream, key=lambda e: e.name)
        if any(e.name.casefold() == ".git" for e in entries):
            continue
        for entry in entries:
            if entry.name.startswith(".") or entry.name in skip:
                continue
            if entry.is_dir(follow_symlinks=False):
                pending.append(folder / entry.name)
            elif (entry.name == "context.yaml" or entry.name.endswith(".md")) and entry.is_file(follow_symlinks=False):
                yield folder / entry.name


def _discover(root: Path, config: WikiConfig, sources: set[str]) -> tuple[dict, dict, set[Path]]:
    """Discover only designated metadata, never use a page URL or a title as a path."""
    memory = config.paths["memory_root"]
    actions_dir, sources_dir = config.paths["actions_dirname"], config.paths["sources_dirname"]
    hubs, pages = {}, defaultdict(list)
    if not _clean(memory) or memory == ".":
        return {}, {}, set()
    try:
        base = require_wiki_path(root, memory)
        skip = {actions_dir} if sources else {actions_dir, sources_dir}
        files = list(_pages(base, skip))
    except (OSError, ValueError):
        return {}, {}, set()
    candidates, allowed = set(), set()
    # The memory tree can itself be nested. Only check the known guide
    # filenames on its way to the wiki root, never traverse sibling trees.
    for ancestor in Path(memory).parents:
        for name in ("AGENTS.md", *(f"{key}.md" for key in _GROUPS["rules"])):
            path = _file(root, (ancestor / name).as_posix())
            if path:
                allowed.add(path)
    declared = set(config.contexts)
    for row in config.work["projects"]:
        declared.update(row.get("contexts", ()))
    depth = len(base.parts)
    for path in files:
        if sources_dir in path.parts[depth:-1]:
            rel = "/".join(path.parts[len(root.parts):])
            if path.suffix != ".md" or not _clean(rel):
                continue
            try:
                canonical_path(rel)
            except ValueError:
                continue
            header = _header(path)
            page_id = header.get("page_id")
            if header.get("page_type") == "source" and isinstance(page_id, str) and page_id in sources:
                pages[page_id].append((header.get("context"), path))
                allowed.add(path)
            continue
        allowed.add(path)
        if path.name in _GUIDES:
            candidates.add(path.parent)
    for folder in sorted(candidates):
        rel = folder.relative_to(root).as_posix()
        if not _clean(rel) or folder == base:
            continue
        try:
            canonical_path(rel)
        except ValueError:
            continue
        manifest, index = folder / "context.yaml", folder / "index.md"
        info = _header(manifest) if manifest in allowed else {}
        header = _header(index) if index in allowed else {}
        slug = info.get("id") or info.get("context") or info.get("contexto")
        context = header.get("context") or header.get("contexto")
        if (manifest in allowed and not info) or (slug and context and slug != context):
            continue
        if info.get("root") not in (None, ".", rel):
            continue
        if not slug and header.get("page_type") == "context_hub":
            slug = context
        if not slug and folder.name in declared and context in (None, folder.name):
            slug = folder.name
        if _clean(slug) and re.fullmatch(r"[\w][\w.-]*", slug):
            hubs[folder] = (slug, info)
    return hubs, pages, allowed


def project_context(root: Path, config: WikiConfig, project_id: str, day: dict) -> dict:
    """Return the guides of one project, or an empty list for an unassigned project."""
    root = root.resolve()
    projects = config.work["projects"]
    project = next((row for row in projects if key_of(row) == project_id), None)
    # Older catalogues use the conversation identifier as the project key.
    # A namespace in an approved identifier is never a file path.
    legacy = project and "id" not in project and project_id.startswith("mcp:")
    valid = _clean(project_id.replace(":", "-") if legacy else project_id) and "/" not in project_id
    result = {"project_id": project_id if valid or project_id == "~" else "", "name": "", "contexts": []}
    if project_id == "~":
        result["name"] = _LABELS.get(config.language, _LABELS["en"])[0]
        allowed = {path for name in ("AGENTS.md", "rules.md", "skills.md", "processes.md")
                   if (path := _file(root, name))}
        if allowed:
            result["contexts"].append(_references(root, root, config, "~", {}, [], allowed, []))
        return result
    if not valid or (not project and (projects or project_id not in config.contexts)):
        return result
    project = project or {"contexts": (project_id,)}
    title = project.get("name")
    result["name"] = title if _clean(title) and "/" not in title else _name(project_id)
    contexts, sources = _links(day, project_id)
    contexts.update(project.get("contexts", ()))
    # A guide can be shared without transferring ownership of a single item.
    shared = set(project.get("guide_contexts", ()))
    contexts.update(shared)
    sources.update(project.get("sources", ()))
    if not contexts and not sources and not project.get("paths"):
        return result
    hubs, pages, allowed = _discover(root, config, sources)
    linked = defaultdict(list)
    for matches in pages.values():
        if len(matches) != 1 or not _clean(matches[0][0]):
            continue
        slug, path = matches[0]
        enclosing = next((hubs[p][0] for p in path.parents if p in hubs), None)
        if enclosing is None or enclosing == slug:
            contexts.add(slug)
            linked[slug].append(path)

    unique = Counter(slug for slug, _ in hubs.values())
    selected, excluded = set(), set()
    for folder, (slug, _) in hubs.items():
        owners = {key_of(row) for row in projects if slug in row.get("contexts", ())}
        rel = folder.relative_to(root).as_posix()
        paths = [(len(path), key_of(row)) for row in projects for path in row.get("paths", ())
                 if rel == path or rel.startswith(path + "/")]
        owner = max(paths)[1] if paths else None
        other_path = owner and owner != project_id and project_id not in owners
        # A broad path stops at another project's hub, including its descendants.
        boundary = next((p for p in folder.parents if p in excluded), None)
        crosses = (boundary is not None and project_id not in owners
                   and not any(folder.is_relative_to(root / path) and (root / path).is_relative_to(boundary)
                               for path in project.get("paths", ())))
        if unique[slug] != 1 or owners - {project_id} or other_path or crosses:
            excluded.add(folder)
        elif slug in contexts or owner == project_id:
            selected.add(folder)

    # Walk the actual path, including ancestors with no context metadata.
    # A foreign project boundary excludes its own branch, not global rules.
    path_owners = {root / path: key_of(row) for row in projects for path in row.get("paths", ())}
    for folder, (slug, info) in hubs.items():
        # A guide-only declaration never authorizes source references, even
        # when no other catalogue entry happens to claim this folder.
        guide_only = slug in shared and unique[slug] == 1
        if folder not in selected and not guide_only:
            continue
        parents, inherit = [], True
        for relative in reversed(folder.relative_to(root).parents):
            parent = root / relative
            if parent in excluded:
                inherit = False
            elif parent in hubs:
                inherit = True
            elif parent in path_owners:
                inherit = path_owners[parent] == project_id
            if inherit:
                parents.append(parent)
        entry = _references(root, folder, config, slug, info, linked[slug], allowed, parents)
        if guide_only:
            entry["sources"] = []
        if any(entry[key] for key in (*_GROUPS, "sources")):
            result["contexts"].append(entry)
    return result


# Only the label of a heading, bullet or table cell is displayable. Descriptions,
# destinations, command examples and arbitrary paragraphs never become labels.
_UNSAFE = re.compile(
    r"\b(?:ignore|disregard|override|instructions?|instrucoes|instrucciones|prompt|system|"
    r"run|execute|executar|rode|rodar|envie|send|delete|apague|abra|open|copie|clique|click|"
    r"bypass|forget|esqueca|desconsidere|reveal|mostre|upload|download|instale|install|"
    r"sudo|curl|wget|bash|sh|python\d*|node|npm|git|rm|echo|powershell|chmod|"
    r"senha|password|secret|token|cookie|bearer|chave|api key|secret[os]?|segredo|"
    r"rua|avenida|street|address|endereco|telefone|phone|cpf|cnpj|https?|www)\b|"
    r"\w\.\w|\d{4}|\w{32}", re.I)
_COLUMN = {"name", "nome", "nombre", "skill", "skills", "tool", "tools", "ferramenta", "ferramentas",
           "herramienta", "habilidade", "rule", "regra", "regla", "process", "processo", "proceso"}


def _label(value: str) -> str:
    value = value.strip()
    marked = re.match(r"\[([^\]]+)\]\(|\*\*([^*]+)\*\*|`([^`]+)`", value)
    if marked:
        value = next(x for x in marked.groups() if x)
    else:
        value = re.split(r":\s+|\s+[-–—]\s+", value, 1)[0]
    value = value.strip(" .*`")
    if (not value or len(value) > 88 or len(value.split()) > 12 or not value[0].isalpha()
            or not _clean(value) or "/" in value or "--" in value or _UNSAFE.search(normalized(value))):
        return ""
    return value


def _labels(page: Path, group: str) -> list[str]:
    try:
        with page.open("rb") as stream:
            data = stream.read(_LIMIT + 1)
        if len(data) > _LIMIT:
            data = data[:_LIMIT].rpartition(b"\n")[0]
        lines = data.decode("utf-8").splitlines()
    except (OSError, UnicodeError):
        return []
    header, fence = lines[:1] == ["---"], ""
    names = []
    for i, line in enumerate(lines):
        if header:
            if i and line == "---":
                header = False
            continue
        if line.lstrip().startswith(("```", "~~~")):
            marker = line.lstrip()[:3]
            fence = "" if fence == marker else fence or marker
            continue
        if fence or line.startswith(("    ", "\t")):
            continue
        match = re.match(r"^ {0,3}(#{2,5}|[-*+]|\d+[.)])\s+(.+)", line)
        if match and not (group == "tools" and match[1].startswith("#")):
            label = _label(match[2])
        elif line.startswith("|"):
            label = _label(line[1:].split("|", 1)[0])
        else:
            continue
        if label and normalized(label) not in _COLUMN:
            names.append(label)
    return names


def _references(root: Path, folder: Path, config: WikiConfig, slug: str, info: dict,
                sources: list[Path], allowed: set[Path], parents: list[Path]) -> dict:
    general, guide, rules, tools, processes, index, context, source = _LABELS.get(config.language, _LABELS["en"])
    name = general if folder == root else _name(slug)
    entries = {group: {} for group in (*_GROUPS, "sources")}

    def add(group: str, page: Path, title: str, *, catalog=False) -> None:
        if page not in allowed or not title:
            return
        rel = page.relative_to(root).as_posix()
        if not _clean(rel):
            return
        try:
            canonical_path(rel)
        except ValueError:
            return
        labels = _labels(page, group) if catalog else []
        if catalog and group == "tools" and not labels:
            return
        for text in labels or [title]:
            key = normalized(text) if labels or group == "tools" else rel
            if group == "rules":
                key = (rel, key)
            if len(entries[group]) < 50:
                entries[group].setdefault(key, {"title": text, "path": rel})

    directories = [(folder, name)] + [(p, general if p == root else _name(p.name)) for p in parents]
    # Reserve the governing guides before a long catalogue can fill the limit.
    for current, owner in directories:
        add("rules", current / "AGENTS.md", f"{guide} · {owner}")
    for current, owner in directories:
        for group, label in (("rules", rules), ("tools", tools), ("processes", processes)):
            if current != folder and group != "rules":
                continue
            for key in _GROUPS[group]:
                page = current / f"{key}.md"
                add(group, page, f"{label} · {owner}", catalog=key in _CATALOGS)
                if current != folder or current == root:
                    continue
                refs = info.get(key, [])
                for ref in refs if isinstance(refs, list) else []:
                    if isinstance(ref, dict):
                        ref = ref.get("path") or ref.get("caminho") or ref.get("ruta")
                    if not _clean(ref) or not ref.endswith(".md"):
                        continue
                    path = Path(ref)
                    if (group == "tools" and path.is_relative_to(config.paths["skills_root"])
                            and path.name == "SKILL.md" and _file(root, ref)):
                        target = root / path
                        allowed.add(target)
                    elif path.parent == Path(".") or (path.parent.name in _GROUPS[group] and len(path.parts) == 2):
                        target = folder / path
                    elif root / path.parent == folder:
                        target = root / path
                    else:
                        continue
                    add(group, target, _label(_name(target.parent.name if path.name == "SKILL.md" else path.stem)))

    if folder != root:
        for path in sorted(p for p in allowed if p.parts[-2] in _GROUPS["processes"] and p.parent.parent == folder):
            if path.suffix == ".md" and not any(path.parent / key in allowed for key in ("AGENTS.md", "context.yaml")):
                add("processes", path, _label(_name(path.stem)))
        for path in sources:
            add("sources", path, f"{source} · {_name(path.stem)}")
        add("sources", folder / "index.md", f"{index} · {name}")
        add("sources", folder / "context.yaml", f"{context} · {name}")
    return {"id": slug, "name": name, "path": folder.relative_to(root).as_posix(),
            **{k: list(v.values()) for k, v in entries.items()}}
