#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# The default only checks. --apply requires an explicit disposable worktree.
set -euo pipefail
export LC_ALL=C
die() { echo "patches: $*" >&2; exit 1; }
[[ $# == 2 && ( $1 == --check || $1 == --apply ) ]] || die 'usage: apply-patches.sh --check|--apply TREE'
src=$(realpath "$2")
cd "$(dirname "$0")/.."
[[ $(git -C "$src" rev-parse HEAD) == "$(cat kernel.version)" &&
   -z $(git -C "$src" status --porcelain) ]] || die 'expected a clean, pinned kernel tree'
mapfile -t series < <(cut -c67- patches/series.sha256)
(("${#series[@]}" > 0)) || die 'empty patch series'
diff -u <(printf '%s\n' "${series[@]}" | sort) <(find patches -name '*.patch' | sort)
sha256sum "${series[@]}" | cmp - patches/series.sha256 || die 'patch manifest mismatch'
series=("${series[@]/#/$PWD/}")
duplicates=$(grep -h '^+++ b/' "${series[@]}" | sort | uniq -d)
[[ -z $duplicates ]] || die "multiple patches for $duplicates"
declare -A ids
for patch in "${series[@]}"; do
    id=$(git patch-id --stable < "$patch" | cut -d' ' -f1)
    [[ $id =~ ^[0-9a-f]{40}$ && ! -v ids[$id] ]] || die "empty or duplicate patch $patch"
    ids[$id]=1
    printf '%s  %s\n' "$id" "${patch##*/}"
    if git -C "$src" apply -R --check "$patch" 2>/dev/null; then
        die "reverse check passed: review upstream overlap in $patch"
    fi
    git -C "$src" apply --check "$patch"
done
git -C "$src" apply --check "${series[@]}"
if [[ $1 == --apply ]]; then
    git -C "$src" apply "${series[@]}"
fi
