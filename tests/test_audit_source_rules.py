"""The audit judges the rules of a source in the page that holds them.

One page may hold a source and its rules, and a wiki may keep its sources in any
folder. The recipe and the lenses are found through the page type and the
``config_ref`` of the source, and never through the name of the folder.
"""
from pathlib import Path

import pytest

import scripts.wiki_audit as audit
from wiki_core.config import WikiConfig

RECIPE = """
## Recipe

```yaml
recipe:
  schema_version: wiki_source_recipe.v1
  platform: {platform}
  locator: synthetic-greenhouse
  source_kind: item
  pipelines:
    - {{ kind: content, cadence_days: 30 }}
  streams:
    - {{ id: notes, selected: true }}
  schedule: {{ mode: on_demand, cadence_days: 0 }}
```
"""
LENS = "\nperspectives_required:\n  - perspective-missing"


def page(page_id: str, page_type: str = "source", *, ref: str = "", rules: str = "", body: str = "") -> str:
    return (f"---\npage_id: {page_id}\npage_type: {page_type}\nconfig_ref: {ref}{rules}\n---\n# {page_id}\n{body}")


@pytest.fixture
def judge(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """What the two checks say of a wiki with these pages."""
    def run(pages: dict[str, str]) -> tuple[list[str], list[str]]:
        for name, text in pages.items():
            (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / name).write_text(text, encoding="utf-8")
        monkeypatch.setattr(audit, "ROOT", tmp_path)
        monkeypatch.setattr(audit, "markdown_files", lambda: sorted(pages))
        audit.parse_frontmatter.cache_clear()
        config = WikiConfig(contexts=("greenhouse",), root_entity={},
                            audit={**WikiConfig().audit, "perspective_coverage_check": True})
        errors: list[str] = []
        warnings: list[str] = []
        audit.audit_source_config_perspectives(errors, config)
        audit.audit_source_recipes(warnings, config)
        return errors, warnings

    yield run
    audit.parse_frontmatter.cache_clear()


def test_the_rules_are_judged_in_the_page_that_holds_them(judge) -> None:
    broken = RECIPE.format(platform="carrier-pigeon")
    one, shared = "memories/greenhouse/fontes/one.md", "memories/sources/shared.md"
    config = "memories/greenhouse/fontes/config/two.md"
    errors, warnings = judge({
        one: page("one", ref=one, rules=LENS, body=broken),
        "memories/greenhouse/fontes/two.md": page("two", ref=config),
        config: page("two-config", "source_config", rules=LENS, body=broken),
        shared: page("shared", rules=LENS, body=broken),
        "memories/sources/talk.md": page("talk", ref=shared),
    })
    judged = sorted([one, config, shared])
    assert sorted(errors) == [f"{rel}: perspectives_required `perspective-missing` is not a perspective page"
                              for rel in judged]
    assert [warning.split("`")[:2] for warning in warnings] == [
        [f"{rel}: recipe: unknown platform ", "carrier-pigeon"] for rel in judged]


def test_a_source_that_is_nobody_s_configuration_stays_as_it_was(judge) -> None:
    config = "memories/sources/config/two.md"
    assert judge({
        "memories/sources/two.md": page("two", ref=config, rules=LENS, body=RECIPE.format(platform="carrier-pigeon")),
        config: page("two-config", "source_config", body=RECIPE.format(platform="manual")),
        "memories/sources/lost.md": page("lost", ref="memories/sources/config/gone.md"),
    }) == ([], [])


@pytest.mark.parametrize("written", ["./{}", '"{}"   # the page with the rules', "{}   # the page with the rules"])
def test_the_reference_is_read_as_the_kit_reads_it(judge, tmp_path: Path, written: str) -> None:
    from wiki_core.source_config import find_source_config

    one = "memories/sources/one.md"
    errors, warnings = judge({one: page("one", ref=written.format(one), rules=LENS,
                                        body=RECIPE.format(platform="carrier-pigeon"))})
    assert find_source_config(tmp_path, WikiConfig(contexts=("greenhouse",)), one)["path"] == one
    assert (len(errors), len(warnings)) == (1, 1)
