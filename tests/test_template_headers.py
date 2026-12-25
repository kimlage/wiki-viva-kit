"""In the header of a template, a comment has its own line.

The flat reader of the kit keeps the comment that follows a value as part of the value, so a page made from the template
had, for example, `active  # active | evaluating | retired` as its status.
"""
import re
from pathlib import Path

import pytest

TEMPLATES = Path(__file__).resolve().parents[1] / "docs/references/templates/wiki"
# At the top of the file, or in the first block of code of the ones that show the page.
HEADERS = {path.name: found[1] for path in sorted(TEMPLATES.glob("*.md"))
           if (found := re.search(r"^---\n(.*?)\n---$", path.read_text(encoding="utf-8"), re.DOTALL | re.MULTILINE))}
# Also a field that comes commented out, for whoever takes the first `#` out.
COMMENT_AFTER_VALUE = re.compile(r"[\s#]*[\w-]+:(?:\s.*)?\s#")


def test_every_template_of_a_page_has_a_header():
    without = {path.name for path in TEMPLATES.glob("*.md")} - HEADERS.keys()
    # An index, and what a company, a person and a team add to the template of the root entity.
    assert without == {"README.md", "root-company.md", "root-person.md", "root-team.md"}


@pytest.mark.parametrize("name", HEADERS)
def test_no_value_has_a_comment_after_it(name):
    assert [line for line in HEADERS[name].splitlines() if COMMENT_AFTER_VALUE.match(line)] == []


@pytest.mark.parametrize(("line", "refused"), [
    ("status: active               # active | retired", True), ("  extends: \"\"  # optional", True), ("- item: a # b", False),
    ("# config_ref: <page>   # optional", True), ("links: # none yet", True),
    ("# active | retired", False), ("status: active", False), ("url: https://example.invalid/#part", False)])
def test_what_is_a_comment_after_a_value(line, refused):
    assert bool(COMMENT_AFTER_VALUE.match(line)) is refused
