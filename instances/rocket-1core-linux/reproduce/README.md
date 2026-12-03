# Rebuild rocket-1core-linux

This instance is based on PEMU's single-core `src/ip_build/RocketTest` design. It has one 64-bit in-order Rocket tile with Sv39 virtual memory, 32 KiB each of L1 instruction and data cache, and a 512 KiB inclusive L2. The 100 MHz configuration maps 8 GiB of DRAM at `0x80000000` and 128 GiB of executable external MMIO at `0x280000000`. The DRAM AXI port starts at zero. See the [physical address map](../../../README.md#physical-address-map) for the port ranges and Linux filesystem placement.

In Vivado, add this instance's [ip/](../ip/) directory to the project IP repositories. The top module is [ChipTop](../ip/src/ChipTop.sv). The Vivado 2023.2 package identifier is `user.org:user:Rocket1Core:1.0`.

## Generate from Scala

Run these commands in Bash on Linux, starting at the root of `dora-chipyard-rtl`. Use a dedicated Chipyard checkout for this instance. Chipyard's [setup guide at the pinned revision](https://github.com/ucb-bar/chipyard/blob/0c91ddb1186c1b8c13fdb54bce6fa6f8e1d5cbe7/docs/Chipyard-Basics/Initial-Repo-Setup.rst) lists the Conda and host prerequisites.

```bash
artifact=$PWD
git clone https://github.com/ucb-bar/chipyard.git ../chipyard-rocket-1core  # git clone <Chipyard URL> <Chipyard folder>
cd ../chipyard-rocket-1core                                                 # cd <Chipyard folder>
git checkout --detach 0c91ddb1186c1b8c13fdb54bce6fa6f8e1d5cbe7
./build-setup.sh riscv-tools --skip-ctags -s 5 --skip-firesim --skip-marshal
source env.sh
"$artifact/instances/rocket-1core-linux/reproduce/rebuild.sh" "$PWD"        # rebuild.sh <Chipyard folder>
```

The script checks the Chipyard and Rocket Chip revisions, installs [Rocket1CoreLinuxConfig.scala](Rocket1CoreLinuxConfig.scala), and applies the [DRAM address translation patch](../../../patches/chipyard.patch) and the [Rocket Chip patch](patches/rocket-chip.patch). The Rocket Chip patch enables Rocket cache-flush instructions and sets the memory bus to 32 bytes per beat. The config selects one `WithNHugeCores` tile and a 128-bit system bus.

For a source export, supply the pinned Chipyard sources and initialized submodule contents. Revision checks use Git metadata when present. Both paths use GNU `patch` and compare the resulting package byte for byte.

The script emits RTL with `make -C sims/verilator verilog CONFIG=Rocket1CoreLinuxConfig` and packages it with the [Vivado wrapper](../../../scripts/build_ip.py) and [rocket_1core_linux.json](rocket_1core_linux.json). It compares the entire generated package with [ip/](../ip/) before placing it in `build/rocket-1core-linux/` under the artifact root. A second argument selects an unused output directory.

## Versions

Chipyard commit `0c91ddb1186c1b8c13fdb54bce6fa6f8e1d5cbe7` pins its submodules, including Rocket Chip `6342f0f3dff235b222c6a071ecd6eb746677d880` and TestChipIP `4b19a1ad06b5f68d3bd331c29ae4a5066a8bc5c1` (the RV64 boot ROM). The Chipyard build selects Chisel 6.7.0, Scala 2.13.16, sbt 1.8.2 and CIRCT firtool 1.75.0. The packaging script uses Python 3.

## Package the checked-in RTL

Run the following from the root of `dora-chipyard-rtl`.

```bash
./instances/rocket-1core-linux/reproduce/rebuild.sh --package-only build/rocket-1core-from-rtl  # rebuild.sh --package-only <output folder>
```

Either build mode checks all 345 IP files. To verify the package fingerprint independently, run the following in the output directory. The expected SHA-256 is `070ec4b84b5ab67f081750ac99666bbe81f784d0d84413dd07ed674ce4b7cbf7`.

```bash
export LC_ALL=C
sha256sum component.xml src/* xgui/* | sha256sum
```

## Source

The original `RocketTestConfig` package is from PEMU commit `d3bf7b7c09e95c22265b463d48a838e7fe059b23`, tree `8b3b78a15b4532d4f72cf801dcd43148de904838`, at `src/ip_build/RocketTest`. It was the reference for reconstructing the original single-core configuration. The packaged RTL, boot ROM device tree, and Vivado metadata here are regenerated for DORA's 8 GiB map.

## Licenses

DORA's original recipe contributions use the [repository MIT license](../../../LICENSE). Imported hardware, source shown in the patch, and generated support code retain their upstream terms. The [component notices](../../../LICENSES/THIRD_PARTY_LICENSES.txt) include the SiFive notice for HardFloat's `DivSqrtRecFN_small.scala`.

To distribute the IP with its notices, run the following from the root of `dora-chipyard-rtl`.

```bash
tar -czf rocket-1core-linux-ip.tar.gz README.md LICENSE LICENSES/THIRD_PARTY_LICENSES.txt instances/rocket-1core-linux/ip
```
