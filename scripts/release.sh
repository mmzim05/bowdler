#!/usr/bin/env bash
set -euo pipefail

# Publishes the version in src/bowdler/__init__.py as a GitHub
# release: packs the app into bowdler-<version>.tar.gz plus its
# .sha256 and the AppImage plus its .sha256 (what the in-app updater
# downloads), tags v<version> and
# creates the release with gh. Raise the version and commit first.

cd "$(dirname "${BASH_SOURCE[0]}")/.."

readonly VERSION_FILE="src/bowdler/__init__.py"
readonly PAYLOAD=(src scripts pyproject.toml uv.lock rules/rules.example.yaml)

version="$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' "$VERSION_FILE")"

if [[ -z "$version" ]]; then
  echo "Error: no version in $VERSION_FILE" >&2
  exit 1
fi
if [[ -n "$(git status --porcelain)" ]]; then
  echo "Error: commit or stash your changes first" >&2
  exit 1
fi
if git rev-parse -q --verify "refs/tags/v$version" >/dev/null; then
  echo "Error: v$version is already tagged; raise the version" >&2
  exit 1
fi

uv run python -m pytest -q

stage="$(mktemp -d)"
trap 'rm -rf "$stage"' EXIT
archive="bowdler-$version.tar.gz"

git archive --format=tar HEAD "${PAYLOAD[@]}" | gzip -n >"$stage/$archive"
(cd "$stage" && sha256sum "$archive" >"$archive.sha256")

scripts/build-appimage.sh
image="Bowdler-$version-x86_64.AppImage"

git tag "v$version"
git push origin "v$version"
gh release create "v$version" "$stage/$archive" "$stage/$archive.sha256" \
  "build/$image" "build/$image.sha256" \
  --title "v$version" --generate-notes
