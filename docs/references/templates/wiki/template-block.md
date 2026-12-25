# Template - template_block

A modular BLOCK defined as a wiki page. The kit ships generic blocks in
`wiki.templates.yaml`; a wiki defines or specializes its own blocks here as
pages (PR-gated, versioned, visible in the world). The `block:` mapping is the
contract — the same schema as the registry `blocks:` section — read structurally
by `wiki_core.template_blocks`.

```yaml
---
page_id: {{page_id}}
page_type: template_block
title: "{{title}}"
context: {{context}}
visibility: private_self
updated_at: {{updated_at}}
stale_after_days: {{stale_after_days}}
moc_parent: memories/system/blocks/index.md
block:
  block_id: wiki.block.example.v1
  family: example
  # interpretation | interface | gate | skill
  kind: interpretation
  # optional: a kit block_id to specialize
  extends: ""
  scope:
    # self | children | descendants | context
    default_mode: descendants
  # page types this block may anchor on
  anchors: []
  # config for this specialization
  config: {}
---
```

# {{title}}

## Purpose

What local transformation this block contributes (interpretation, interface,
gate or skill) and to which scope.

## Contract

- Inputs it reads / outputs it emits.
- Config it accepts.
- Gates it requires; privacy it never relaxes.

## Related

- Parent MOC: [memories/index.md](../../../../memories/index.md) (a real block page sets its own blocks index)
