#!/usr/bin/env bash
# shellcheck source-path=SCRIPTDIR
# Install the approved web UI without replacing a running release in place.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
source "$SCRIPT_DIR/common.sh"

[[ "${INSTALL_AI_OPENCHAMBER:-false}" == true ]] || exit 0
[[ "${DOTFILES_PACKAGES_APPROVED:-false}" == true ]] || die "OpenChamber requires an approved package plan"
version=$(package_target npm @openchamber/web)
if [[ -z "$version" && "$(package_plan_field npm @openchamber/web 3)" == check ]]; then
    # The plan was approved before Node and npm were available.
    # shellcheck source=../home/dot_config/opencode/npm-candidate.sh
    source "$SCRIPT_DIR/../home/dot_config/opencode/npm-candidate.sh"
    version=$(_resolve_npm_candidate @openchamber/web latest)
fi
release_version_valid "$version" || die "OpenChamber requires a resolved npm version"
root="$HOME/.local/share/openchamber-web"
mkdir -p "$root/releases"
stage=$(mktemp -d "$root/releases/$version.XXXXXX")
args=(install -g --prefix "$stage" --engine-strict --no-audit --no-fund)
npm_version=$(npm --version)
if [[ "$npm_version" =~ ^([0-9]+)\.([0-9]+)\. ]] &&
    (( BASH_REMATCH[1] > 11 || (BASH_REMATCH[1] == 11 && BASH_REMATCH[2] >= 16) )); then
    args+=("--allow-scripts=@parcel/watcher,node-pty")
fi
if ! npm "${args[@]}" "@openchamber/web@$version" || [[ "$("$stage/bin/openchamber" --version)" != "$version" ]]; then
    rm -rf -- "$stage"
    die "OpenChamber $version did not install and verify; the previous release remains active"
fi
link="$stage/.activate"
ln -s "$stage" "$link"
atomic_replace_path "$link" "$root/current"
info "OpenChamber $version ready; run openchamber-local to start it"
