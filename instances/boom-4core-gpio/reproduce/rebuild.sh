#!/usr/bin/env bash
set -euo pipefail

recipe=$(cd "$(dirname "$0")" && pwd)
config_name=BoomGPIOConfig
revision=0c91ddb1186c1b8c13fdb54bce6fa6f8e1d5cbe7
components=(boom rocket-chip)
chipyard_patch="$recipe/patches/chipyard.patch"
firrtl_usage=" | --from-firrtl"

lower_firrtl() {
    local gen=$1 firtool=${FIRTOOL:-firtool}
    if [[ $("$firtool" --version) != *"CIRCT firtool-1.75.0"* ]]; then
        echo "Set FIRTOOL to the firtool 1.75.0 executable." >&2
        return 1
    fi
    mkdir -p "$gen/gen-collateral"
    gzip -dc "$recipe/BoomGPIO.fir.gz" > "$gen/$design.fir"
    gzip -dc "$recipe/annotations.json.gz" > "$gen/annotations.json"
    "$firtool" --format=fir --export-module-hierarchy --verify-each=true \
        --warn-on-unprocessed-annotations --disable-annotation-classless --disable-annotation-unknown \
        --lowering-options="$(cat "$recipe/lowering-options")" --repl-seq-mem \
        --repl-seq-mem-file="$gen/$design.mems.conf" --annotation-file="$gen/annotations.json" \
        --split-verilog -o "$gen/gen-collateral" "$gen/$design.fir"
    cp "$reference/src/$design.top.mems.v" "$gen/gen-collateral/"
    cp "$recipe/top.f" "$gen/$design.top.f"
}

source "$recipe/../../../scripts/rebuild_ip.sh"
