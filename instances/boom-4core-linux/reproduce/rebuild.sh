#!/usr/bin/env bash
set -euo pipefail

recipe=$(cd "$(dirname "$0")" && pwd)
config_name=Boom4CoreLinuxConfig
revision=0c91ddb1186c1b8c13fdb54bce6fa6f8e1d5cbe7
components=(boom rocket-chip)
source "$recipe/../../../scripts/rebuild_ip.sh"
