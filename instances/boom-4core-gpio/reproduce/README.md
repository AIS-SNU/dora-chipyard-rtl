# Rebuild boom-4core-gpio

The Linux boot-time benchmark uses four medium BOOM v3 harts at 100 MHz. Hart 0 leaving the boot ROM's initial WFI raises `rocket_boot_start`. Userspace raises GPIO0 to end the measurement. DRAM spans `0x80000000`–`0x1FFFFFFFF` (6 GiB). Both DRAM AXI address channels carry CPU physical addresses. [Scala configuration](BoomGPIOConfig.scala) · [Device tree](BoomGPIO.dts)

For Vivado 2023.2, add [ip/](../ip/) to the IP repositories and select `user.org:user:Boom4CoreGPIO:1.0`. Verilator uses the same [ChipTop RTL](../ip/src/ChipTop.sv).

## Generate from Scala

From the root of `dora-chipyard-rtl`, use a dedicated checkout of the pinned Chipyard revision. Install the Linux and Conda prerequisites listed in the [Chipyard setup guide](https://github.com/ucb-bar/chipyard/blob/0c91ddb1186c1b8c13fdb54bce6fa6f8e1d5cbe7/docs/Chipyard-Basics/Initial-Repo-Setup.rst).

```bash
artifact=$PWD
git clone https://github.com/ucb-bar/chipyard.git ../chipyard-boom-gpio  # git clone <Chipyard URL> <Chipyard folder>
cd ../chipyard-boom-gpio                                                 # cd <Chipyard folder>
git checkout --detach 0c91ddb1186c1b8c13fdb54bce6fa6f8e1d5cbe7
./build-setup.sh riscv-tools --skip-ctags -s 5 --skip-firesim --skip-marshal
source env.sh
"$artifact/instances/boom-4core-gpio/reproduce/rebuild.sh" "$PWD"        # rebuild.sh <Chipyard folder>
```

The script checks BOOM `3d305f2f` and Rocket Chip `6342f0f3` against the Chipyard revision, installs `BoomGPIOConfig`, applies the instance's [patches](patches/), and runs `make -C sims/verilator verilog CONFIG=BoomGPIOConfig`. Chipyard pins Chisel 6.7.0 and firtool 1.75.0. Packaging uses Python 3 and the [instance configuration](boom_4core_gpio.json).

## Rebuild from archived inputs

Run either command from the root of `dora-chipyard-rtl`. The FIRRTL flow requires gzip and firtool 1.75.0 on `PATH`, or an executable selected with `FIRTOOL`. It lowers the archived FIRRTL and annotations and reuses Chipyard's generated SRAM implementation. The package-only flow uses the checked-in RTL and Python 3. [firtool 1.75.0 download](https://github.com/llvm/circt/releases/tag/firtool-1.75.0)

```bash
./instances/boom-4core-gpio/reproduce/rebuild.sh --from-firrtl build/gpio-from-firrtl  # rebuild.sh --from-firrtl <output folder>
./instances/boom-4core-gpio/reproduce/rebuild.sh --package-only build/gpio-from-rtl    # rebuild.sh --package-only <output folder>
```

Each mode compares all 449 IP files with the checked-in package. The default output is `build/boom-4core-gpio/`. A second argument selects an unused output directory.

## Licenses

The [repository license](../../../LICENSE) covers DORA contributions. The [third-party notices](../../../LICENSES/THIRD_PARTY_LICENSES.txt) accompany the generated CPU. To distribute the IP separately, run this from the repository root.

```bash
tar -czf boom-4core-gpio-ip.tar.gz README.md LICENSE LICENSES/THIRD_PARTY_LICENSES.txt instances/boom-4core-gpio/ip
```
