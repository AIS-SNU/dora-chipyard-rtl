# Sourced by each instance's rebuild.sh with its config, revision and patched components.

if (( $# < 1 || $# > 2 )); then
    echo "Usage: $0 <chipyard-source-directory | --package-only${firrtl_usage:-}> [new-output-directory]" >&2
    exit 2
fi

core=$(dirname "$recipe")
instance=$(basename "$core")
reference="$core/ip"
root=$(cd "$core/../.." && pwd)
output=$(realpath -m "${2:-$root/build/$instance}")
if [[ -e $output || -L $output ]]; then
    echo "Output already exists: $output. Choose a new output directory." >&2
    exit 1
fi

design=chipyard.harness.TestHarness.$config_name
if [[ $1 == --from-firrtl ]] && ! declare -F lower_firrtl >/dev/null; then
    echo "This instance has no archived FIRRTL inputs." >&2
    exit 2
fi
if [[ $1 != --package-only && $1 != --from-firrtl ]]; then
    chipyard=$(cd "$1" && pwd)
    if [[ -e $chipyard/.git && $(git -C "$chipyard" rev-parse HEAD) != "$revision" ]]; then
        echo "Use a dedicated Chipyard checkout at $revision." >&2
        exit 1
    fi
    config="$chipyard/generators/chipyard/src/main/scala/config/$config_name.scala"
    if [[ -e $config ]] && ! cmp -s "$recipe/$config_name.scala" "$config"; then
        echo "A different config already exists at $config." >&2
        exit 1
    fi
    patch_trees=("$chipyard")
    patch_files=("${chipyard_patch:-$root/patches/chipyard.patch}")
    for component in "${components[@]}"; do
        tree="$chipyard/generators/$component"
        if [[ -e $chipyard/.git && $(git -C "$tree" rev-parse HEAD) != "$(git -C "$chipyard" rev-parse "HEAD:generators/$component")" ]]; then
            echo "Initialize $component at the revision recorded by Chipyard." >&2
            exit 1
        fi
        patch_trees+=("$tree")
        patch_files+=("$recipe/patches/$component.patch")
    done

    pending=()
    for i in "${!patch_files[@]}"; do
        options=(-s -d "${patch_trees[i]}" -p1 --batch --fuzz=0 -i "${patch_files[i]}")
        if patch "${options[@]}" --dry-run --forward >/dev/null; then
            pending+=("$i")
        elif ! patch "${options[@]}" --dry-run --force --reverse >/dev/null; then
            echo "Conflicting source patch: ${patch_files[i]}" >&2
            exit 1
        fi
    done
    for i in "${pending[@]}"; do
        patch -s -d "${patch_trees[i]}" -p1 --batch --fuzz=0 --forward -i "${patch_files[i]}"
    done
    if [[ ! -e $config ]]; then
        cp "$recipe/$config_name.scala" "$config"
    fi
    make_args=()
    if [[ ! -e $chipyard/.git ]]; then
        # Source exports contain initialized submodules without their Git metadata
        make_args+=(CHECK_SUBMODULES_COMMAND=:)
    fi
    make -C "$chipyard/sims/verilator" verilog CONFIG="$config_name" "${make_args[@]}"
fi

mkdir -p "$(dirname "$output")"
stage=$(mktemp -d "$(dirname "$output")/.$instance.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
if [[ $1 == --package-only ]]; then
    mkdir -p "$stage/generated-src/$design"
    ln -s "$reference/src" "$stage/generated-src/$design/gen-collateral"
elif [[ $1 == --from-firrtl ]]; then
    lower_firrtl "$stage/generated-src/$design"
else
    mkdir "$stage/generated-src"
    ln -s "$chipyard/sims/verilator/generated-src/$design" "$stage/generated-src/$design"
fi
(
    cd "$stage"
    python3 "$root/scripts/build_ip.py" "$recipe/${instance//-/_}.json"
)
package="$stage/build/$instance"
# The wrapper records its inputs alongside the IP. The recipe keeps that JSON.
rm -- "$package/build_config.json"
diff -qr "$reference" "$package"
mv -Tn "$package" "$output"
if [[ -d $package ]]; then
    echo "Another process created $output during the build." >&2
    exit 1
fi
echo "Verified Vivado package: $output"
