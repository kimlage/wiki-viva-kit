#!/usr/bin/env bash
# Install `wiki` from an archive of the kit, as a person does, and use it in a small wiki without a copy of the kit.
# The version that this wiki names is the commit of this checkout, with a number that exists only here.
set -euo pipefail

archive=$1
kit=$(git rev-parse --show-toplevel)
commit=$(git rev-parse HEAD)
place=$(mktemp -d)
trap 'chmod -R u+w "$place"; rm -rf "$place"' EXIT
export HOME="$place/home" UV_TOOL_BIN_DIR="$place/home/.local/bin" GIT_CONFIG_GLOBAL="$place/gitconfig"
export PATH="$UV_TOOL_BIN_DIR:$PATH"

git clone --quiet --bare --shared "$kit" "$place/kit"
git -C "$place/kit" tag v9999.0.0 "$commit"
git config --file "$GIT_CONFIG_GLOBAL" "url.file://$place/kit.insteadOf" https://github.com/kimlage/wiki-viva-kit

uv tool install --managed-python --compile-bytecode "wiki-viva @ $archive"
"$(uv tool dir)/wiki-viva/bin/python" -c "import docx, jsonschema, markdown_it, openpyxl, pypdf, yaml"

page() {
  cat <<END
---
page_id: $1
page_type: $2
title: $3
context: garden
visibility: private_self
updated_at: $(date +%F)
stale_after_days: 9999
sources_policy: internal
gate: github_pr
sensitive_data_policy: private
tags: [status/active]
status: active
---

# $3

$4
END
}

mkdir -p "$place/garden/memories/garden"
cd "$place/garden"
git init --quiet
cat > wiki.config.yaml <<'END'
repo_id: synthetic-garden
contexts: garden
check:
  run: [secrets, personal_data, fields, links, references, orphans, repetition, quality]
root_entity:
  page: memories/garden/index.md
audit:
  core_pages: [memories/index.md]
END
page index root_index "Garden wiki" "- [Garden](garden/index.md)" > memories/index.md
page garden context_hub "Garden" "The beds and the tools." > memories/garden/index.md

wiki use
wiki version
cd memories/garden
for name in wiki wiki-viva; do
  "$name" check | tee "$place/answer"
  head -n 1 "$place/answer" | grep -qF "kit $(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$kit/wiki_core/__init__.py"), answered by ~/.local/bin/$name."
done

# The hook of Git before a push, with the PATH of a service. This file goes in a push too, so the secret is made here.
cd "$place/garden"
export GIT_AUTHOR_NAME=Synthetic GIT_AUTHOR_EMAIL=synthetic@example.invalid
export GIT_COMMITTER_NAME=$GIT_AUTHOR_NAME GIT_COMMITTER_EMAIL=$GIT_AUTHOR_EMAIL
git init --quiet --bare "$place/remote"
wiki pre-push --install
push() {
  git add . && git commit --quiet --message "$1" &&
    env -i HOME="$HOME" PATH=/usr/bin:/bin GIT_CONFIG_GLOBAL="$GIT_CONFIG_GLOBAL" git push --quiet "$place/remote" HEAD
}
push "A wiki"
printf 'token=sk-%s-%048d\n' proj 0 > note.txt
if push "A secret" 2> "$place/answer"; then
  echo "A push with a secret went to the remote." >&2
  exit 1
fi
grep -F "pre-push blocked: secret detected" "$place/answer"
