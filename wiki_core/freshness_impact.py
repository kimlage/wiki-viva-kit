"""Stable repository evidence for the cockpit source review queue."""
from __future__ import annotations

import datetime as dt
import hashlib
from pathlib import Path
from typing import Any

from wiki_core.append_only import leave_old_citations
from wiki_core.config import WikiConfig
from wiki_core.frontmatter import frontmatter_parsing_cache
from wiki_core.information_impact import evaluate_information_impact
from wiki_core.information_relations import REFERENCE, authored_graph, body_link_cache
from wiki_core.paths import WikiPaths
from wiki_core.traversal import wiki_markdown_files


def input_hashes(root: Path, config: WikiConfig, evidence_paths=()) -> dict[str, str | None]:
    files = sorted(wiki_markdown_files(root / str(config.paths["memory_root"]), wiki_root=root))
    files.append(root / "wiki.config.yaml")
    result = {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
              for p in files}
    from wiki_core.source_integrity import _worktree_entry
    for ref in sorted(evidence_paths):
        path = root / ref
        if path.exists() or path.is_symlink():
            result[ref] = hashlib.sha256(_worktree_entry(root, "100755" if path.stat().st_mode & 0o111 else "100644", ref)).hexdigest()
        else:
            result[ref] = None
    return result


@frontmatter_parsing_cache()
@body_link_cache()
def repository_report(root: Path, config: WikiConfig, base_ref: str, *,
                      today: dt.date | None = None) -> dict[str, Any]:
    """Compare one ancestor to a stable worktree for a cockpit review job."""
    from scripts.wiki_page_graph import project_memory_at_commit, collect_git_changes, run_git

    if not base_ref:
        raise ValueError("source review requires a base")
    base_sha = run_git(["rev-parse", "--verify", f"{base_ref}^{{commit}}"], root=root).strip()
    head = run_git(["rev-parse", "--verify", "HEAD"], root=root).strip()
    run_git(["merge-base", "--is-ancestor", base_sha, head], root=root)
    before = input_hashes(root, config)
    changes = collect_git_changes(base_sha, root=root)
    current = authored_graph(root, config)
    base = project_memory_at_commit(base_sha,
        lambda temp, cfg: authored_graph(temp,cfg,normative_root=root,normative_revision=base_sha), root=root)
    paths = WikiPaths(root, config)
    old_citations = leave_old_citations(current, base, paths)
    changed = set(changes.paths)
    # Referenced tracked artifacts are ordinary source dependencies, without a
    # separately authored hash registry. Retain old links when an artifact or
    # citation is removed. Ignored caches and external URLs remain source-owner
    # concerns; they cannot become implicit inputs through a Markdown link.
    base_tracked = set(run_git(["ls-tree", "-r", "--name-only", "-z", base_sha], root=root).split("\0"))
    tracked = set(base_tracked)
    tracked.update(run_git(["ls-files", "-z"], root=root).split("\0"))
    memory_paths = set(current["nodes"]) | set(base["nodes"])
    evidence = {e["target"] for g in (base, current) for e in g["edges"]
                if e["type"] in REFERENCE | {"historical_support", "operational_prerequisite", "projection_state", "projection"}
                and e.get('requirement',{}).get('source_kind') != 'mandatory' and e["target"] in tracked} - memory_paths
    for edge in current['edges']:
        if (edge['type']=='projection' and edge['target'] not in memory_paths and edge['target'] not in tracked):
            current['errors'].append(f"{edge['path']}: projection input must be a tracked repository artifact: {edge['target']}")
    before.update({p: h for p, h in input_hashes(root, config, evidence).items() if p in evidence})
    for graph in (base, current):
        graph["evidence_paths"] = evidence
        graph["missing_evidence"] = {p for p in evidence if before[p] is None}
        graph["nodes"].update({p: {} for p in evidence})
        # Track a declared external rule as metadata only, so its changed Git
        # path seeds traversal without reading its body as factual evidence.
        for edge in graph['edges']:
            if edge.get('requirement',{}).get('source_kind') == 'mandatory':
                graph['nodes'].setdefault(edge['target'],{})
    current_citations = {e["target"] for e in current["edges"] if e["type"] in REFERENCE}
    current["reviewable_evidence"] = {
        p for p in evidence & base_tracked
        if before[p] is not None or p not in current_citations
    }
    result = evaluate_information_impact(current, base, changed, today=today or dt.date.today())
    from wiki_core.information_use import bind_verification_coverage, assess_information_use
    qualified = bind_verification_coverage(root,current)
    usage=[]
    for path, values in current['nodes'].items():
        if values.get('action_state') not in {'open','in_progress'}:continue
        assessment=assess_information_use(qualified,path,now=dt.datetime.combine(today,dt.time(12),dt.timezone.utc)
            if today is not None else dt.datetime.now(dt.timezone.utc))
        if assessment['requirements']:
            usage.append(assessment)
            for requirement in assessment['requirements']:
                if not requirement['ready']:
                    if {'information_superseded', 'information_superseded_evidence'} & set(requirement['blockers']):
                        result['integrity_blockers'].append({'path':path,'reason':'superseded_information_in_active_use'})
                    result['pending_reviews'].append({'path':path,'seed':requirement['target'],
                        'fields':requirement['fields'],'causes':[],'chain':[],
                        'state':'review_pending','priority':'immediate','reason':'current_information_unusable',
                        'blockers':requirement['blockers'],'verification_performed':False})
    result['information_use'] = usage
    result['ok'] = not result['integrity_blockers'] and not result['relation_errors']
    result['blockers'] = [{**r, 'state': 'unknown', 'seed': r['path']} for r in result['integrity_blockers']]
    result['unrelated_debt'] = []  # ordinary age diagnostics remain in the frontmatter audit
    result['removed_pages'] = sorted(set(base['nodes']) - set(current['nodes']))
    result['evaluated_on'] = (today or dt.date.today()).isoformat()
    if (before != input_hashes(root, config, evidence)
            or changes != collect_git_changes(base_sha, root=root)
            or head != run_git(["rev-parse", "--verify", "HEAD"], root=root).strip()):
        raise ValueError("freshness inputs changed during evaluation; rerun on stable inputs")
    result.update(base_sha=base_sha, head_sha=head, input_sha256=before,
                  changed_paths=sorted(changes.paths), untracked_paths=sorted(changes.untracked_paths),
                  old_entries=[citation._asdict() for citation in old_citations
                               if citation.cites in base_tracked and not (root / citation.cites).exists()])
    return result
