# Rebuild boom-4core-linux

This four-core BOOM design is based on PEMU’s `src/ip_build/BoomDeadFix` package. To use it in Vivado, add the directory containing [component.xml](../ip/component.xml) to the project's IP repositories. The packaged IP identifier is `user.org:user:Boom4Core:1.0`, and the RTL top is [ChipTop](../ip/src/ChipTop.sv). The package specifies Vivado 2023.2 and a 100 MHz clock. The CPU maps 8 GiB of DRAM at `0x80000000` and 128 GiB of non-executable external MMIO at `0x280000000`. The DRAM AXI port starts at zero. See the [physical address map](../../../README.md#physical-address-map) for the port ranges and Linux filesystem placement.

Run these commands in Bash on Linux from the root of `dora-chipyard-rtl`.

## Generate from Scala

Prepare a dedicated Chipyard checkout. Chipyard's setup uses Conda and installs its pinned hardware toolchain, including firtool 1.75.0. Follow the prerequisites in the [setup guide for this revision](https://github.com/ucb-bar/chipyard/blob/0c91ddb1186c1b8c13fdb54bce6fa6f8e1d5cbe7/docs/Chipyard-Basics/Initial-Repo-Setup.rst).

```bash
artifact=$PWD
git clone https://github.com/ucb-bar/chipyard.git ../chipyard-boom-4core  # git clone <Chipyard URL> <Chipyard folder>
cd ../chipyard-boom-4core                                                 # cd <Chipyard folder>
git checkout --detach 0c91ddb1186c1b8c13fdb54bce6fa6f8e1d5cbe7
./build-setup.sh riscv-tools --skip-ctags -s 5 --skip-firesim --skip-marshal
source env.sh
"$artifact/instances/boom-4core-linux/reproduce/rebuild.sh" "$PWD"        # rebuild.sh <Chipyard folder>
```

The script installs [Boom4CoreLinuxConfig.scala](Boom4CoreLinuxConfig.scala) in the checkout, applies the [shared DRAM translation patch](../../../patches/chipyard.patch) and the [BOOM and Rocket Chip patches](patches/), runs `make -C sims/verilator verilog CONFIG=Boom4CoreLinuxConfig`, and packages the newly emitted Verilog with the [Vivado wrapper](../../../scripts/build_ip.py). It compares the full contents of `src/`, `xgui/`, and `component.xml` to the packaged [Vivado IP](../ip/). On success it places the result in `build/boom-4core-linux/` under the artifact root. Pass a second argument to choose a different, unused output directory. Repeated runs accept patches already applied by the script.

## Versions used for this instance

The Chipyard commit pins its submodules. For a checkout, `rebuild.sh` checks the Chipyard, BOOM, and Rocket Chip revisions. For a source export, supply the pinned sources with all required submodules present. Both paths apply the patches with GNU `patch`. Chipyard's build files select Chisel, Scala, and sbt. Its environment setup supplies firtool. The final byte comparison checks the resulting IP.

| Input | Version or purpose |
| --- | --- |
| Chipyard | `0c91ddb1186c1b8c13fdb54bce6fa6f8e1d5cbe7`, with the submodule revisions recorded in that commit |
| BOOM | `3d305f2ff5dab9371d9c95754888d4b49baea556` with changes to the cache-flush setting, branch predictor initialization, return-address validity, probe handling, and early GrantAck |
| Rocket Chip | `6342f0f3dff235b222c6a071ecd6eb746677d880` with a 256-bit memory bus and configurable MMIO execute permission |
| TestChipIP | `4b19a1ad06b5f68d3bd331c29ae4a5066a8bc5c1` supplies the RV64 boot ROM |
| Rocket Chip Inclusive Cache | `8e157c808c8ba019b6fdb42232c4e6ac6b11b439` |
| Rocket Chip Blocks | `c8c14f7b47c3c790022c293bc7e4309f5c5ed523` |
| HardFloat | `4225367ed282aadd70f4cbd131f6959f4d00c502` |
| Diplomacy | `6590276fa4dac315ae7c7c01371b954c5687a473` |
| Chisel / Scala | Chisel `6.7.0` and Scala `2.13.16` from Chipyard's `build.sbt` |
| sbt / Java | sbt `1.8.2` from `project/build.properties`. The verified build ran on Java `20.0.2-internal`. |
| CIRCT firtool | `1.75.0` from `conda-reqs/circt.json`, also recorded in the emitted RTL headers |
| Packaging | Python 3 standard library and [boom_4core_linux.json](boom_4core_linux.json), with Vivado 2023.2 as the IP metadata version |

This recipe was verified by compiling the generators from the pinned sources, elaborating `Boom4CoreLinuxConfig`, and comparing all 469 package files byte for byte. The original configuration and component patches were reconstructed from the generator checkout and the historical PEMU package. The original build did not record a Scala source revision. The wrapper comes from `chipyard_wrapper/build_ip.py` (original SHA-256 `0e239fa622bd303ae24ff632fb8577854f4df52535834890fdeb993442e6ecef`), with portable paths and DORA's AXI address-space defaults.

## Package the checked-in RTL

To recreate only the Vivado packaging with Python 3, use the RTL already in this artifact. Choose a separate output directory if you also used the Scala flow.

```bash
./instances/boom-4core-linux/reproduce/rebuild.sh --package-only build/packaged-from-rtl  # rebuild.sh --package-only <output folder>
```

Both modes use the same package comparison. To fingerprint the 469 delivered files independently, run the following in the **output package** directory. The reference digest is `ae44b1034477e6e21cbf2e69197c1b691d891d50c53783eaf0084561af86f95a`.

```bash
export LC_ALL=C
sha256sum component.xml src/* xgui/* | sha256sum
```

## Source

The original `BoomTestConfig` package is from PEMU commit `29f6aaaf9b58934e0c93710bed83c4311e1251eb`, directory tree `3a2bd8a730b3d9ebea3cd5307e945299c77266ad` (`src/ip_build/BoomDeadFix`). It was the reference for reconstructing the original four-core design. The RTL, boot ROM device tree, and Vivado metadata here are regenerated for DORA's 8 GiB map.

[boom_4core_linux.json](boom_4core_linux.json) supplies the Vivado wrapper with the design name, relative paths, and AXI address spaces. The historical packaging config had SHA-256 `5fd01bd96a8750f31c22cfcafea9d463e2dafc777be60afbccdcfaba14bdbcc9`.

## Licenses

The [repository MIT license](../../../LICENSE) covers DORA's original contributions to this recipe. The patches cover Chipyard, BOOM, and Rocket Chip. Their upstream source and context lines retain those projects' terms. The [component notices](../../../LICENSES/THIRD_PARTY_LICENSES.txt) include the upstream terms for the components used in this IP.

When distributing the checked-in or rebuilt IP separately, include the repository license and component notices alongside the IP. To package the checked-in IP with its notices, run the following command from the repository root.

```bash
tar -czf boom-4core-linux-ip.tar.gz README.md LICENSE LICENSES/THIRD_PARTY_LICENSES.txt instances/boom-4core-linux/ip
```

The entry labeled `rocket-chip/LICENSE.SiFive` contains the license referenced by `ip/src/plusarg_reader.v`. The Chisel license comes from tag `v6.7.0` and the Diplomacy license text comes from commit `fd90eb0784cc2e1e9857d3208380cf6856ce2ef1`.

The shared file also includes source-specific notices for BOOM and HardFloat, grouped by the Scala files named in the RTL. The two generic digital I/O cell modules come from Chipyard's `IOCell.scala`. The first 192 bytes of the ROM in `ip/src/TLROM.sv` match TestChipIP's `bootrom.rv64.img`.

The register-initialization header in the emitted SystemVerilog comes from [CIRCT firtool 1.75.0](https://github.com/llvm/circt/blob/firtool-1.75.0/lib/Conversion/SeqToSV/SeqToSV.cpp). The initialization code in the generated memory Verilog uses the [FIRRTL2 Verilog emitter](https://github.com/ucb-bar/firrtl2/blob/09156cae09cb37c530322c6005649d2380c3eb0e/src/main/scala/firrtl2/backends/verilog/VerilogEmitter.scala). Their notices are labeled `circt/LICENSE` and `firrtl2/LICENSE.apache` in the shared file.
