# DORA Chipyard RTL

This repository holds the RISC-V CPUs used by [DORA](https://github.com/AIS-SNU/DORA). Each CPU was generated with [Chipyard](https://github.com/ucb-bar/chipyard) and packaged as a Vivado IP, so DORA's FPGA examples can use it without a Chipyard installation. DORA includes this repository as a submodule at `examples/common/dora-chipyard-rtl`.

This README has two parts:

- **[Part 1: Instructions](#part-1-instructions)** shows how to use a CPU in Vivado. Start here.
- **[Part 2: Details](#part-2-details)** explains the files, the address map and the licenses.

## Part 1: Instructions

### Choose a CPU

| Instance | CPU | DRAM | Vivado IP | Used by the DORA example |
|---|---|---|---|---|
| [rocket-1core-linux](instances/rocket-1core-linux/) | One in-order Rocket core | 8 GiB | `Rocket1Core` | RISC-V Integration |
| [boom-4core-linux](instances/boom-4core-linux/) | Four out-of-order BOOM cores | 8 GiB | `Boom4Core` | RISC-V Integration |
| [boom-4core-gpio](instances/boom-4core-gpio/) | Four BOOM cores with boot timing and GPIO | 6 GiB | `Boom4CoreGPIO` | Linux Boot Time |

All three run at 100 MHz, and their RTL top is `ChipTop`.

### Use it in Vivado

In DORA, the example scripts add the CPU for you. To use a CPU in your own Vivado 2023.2 project, add the instance's `ip/` folder to the IP repositories and create the IP. For the single-core Rocket:

```tcl
set_property ip_repo_paths /path/to/dora-chipyard-rtl/instances/rocket-1core-linux/ip [current_project]  ;# ip_repo_paths <instance folder>/ip
update_ip_catalog
create_bd_cell -type ip -vlnv user.org:user:Rocket1Core:1.0 rocket_0  ;# user.org:user:<IP name>:1.0 <cell name>
```

For another CPU, use its `ip/` folder and its IP name from the table. Every IP is named `user.org:user:<IP name>:1.0`. Connect its memory port as described in [Physical address map](#physical-address-map).

### Regenerate a CPU

The packaged IPs are checked in, so you need this only to change a CPU. Each instance's `reproduce/` folder has a recipe that builds the CPU from a pinned Chipyard revision and compares the result with the checked-in IP:

- [rocket-1core-linux](instances/rocket-1core-linux/reproduce/README.md)
- [boom-4core-linux](instances/boom-4core-linux/reproduce/README.md)
- [boom-4core-gpio](instances/boom-4core-gpio/reproduce/README.md), which can also be rebuilt from archived inputs without Chipyard

---

## Part 2: Details

Nothing below is needed to use a CPU. It explains how the repository is organized and how the CPUs connect to memory.

### Directory structure

```text
dora-chipyard-rtl/
├── instances/
│   ├── rocket-1core-linux/
│   │   ├── ip/               Packaged Vivado IP
│   │   └── reproduce/        Recipe to regenerate the IP
│   ├── boom-4core-linux/     Same layout
│   └── boom-4core-gpio/      Same layout
├── patches/                  Chipyard patch shared by the CPUs
├── scripts/                  IP packaging and rebuild helpers
├── LICENSE                   MIT License for DORA's contributions
└── LICENSES/                 Third-party license notices
```

### Physical address map

`rocket-1core-linux` and `boom-4core-linux` use this map. The endpoints are inclusive.

| Region | CPU physical addresses | Addresses on the external AXI port |
| --- | --- | --- |
| DRAM (8 GiB) | `0x80000000` – `0x27FFFFFFF` | `axi4_mem` carries `0x0` – `0x1FFFFFFFF` |
| External MMIO (128 GiB) | `0x280000000` – `0x227FFFFFFF` | `axi4_mmio` carries the CPU physical address |

The [Chipyard patch](patches/chipyard.patch) subtracts `0x80000000` on the DRAM read and write address channels, so DRAM starts at address 0 on `axi4_mem`. Each channel has a two-entry queue. Both AXI master ports carry 256-bit data. Vivado describes the MMIO master with a zero-based 38-bit address space so it can represent the entire CPU window.

For a Linux root filesystem held in host memory at the start of MMIO, set the Linux PHRAM base to `0x280000000` and map that address to the filesystem buffer in the host bridge. For an 8 GiB filesystem image, the kernel argument is `phram.phram=my_disk,0x280000000,8Gi`. A bridge that adds an offset needs `buffer_dma_address - 0x280000000`. Host accesses through `axi4_fbus` use CPU physical addresses, including `0x80000000` for the start of DRAM.

`boom-4core-gpio` is different. It has 6 GiB of DRAM at `0x80000000`–`0x1FFFFFFFF`, and its memory AXI port carries CPU physical addresses. GPIO0 is at `0x10010000` and the UART at `0x10020000`. [GPIO instance and device tree](instances/boom-4core-gpio/reproduce/README.md)

### Licensing

The [MIT License](LICENSE) applies to original DORA contributions in this repository, including build instructions, rebuild scripts, and DORA-authored changes to configurations and patches.

The packaging wrapper, `scripts/build_ip.py`, came from `chipyard_wrapper`. Its source copy has no license notice. The [reproduction notes](instances/boom-4core-linux/reproduce/README.md#versions-used-for-this-instance) record its provenance.

Each instance's `ip/` contains generated RTL and packaging material from the sources listed in its reproduction notes. Imported material, including upstream code shown in patches, retains its original license terms. The [component notices](LICENSES/THIRD_PARTY_LICENSES.txt) contain the upstream licenses and attributions. To ship an IP separately, see the distribution instructions for [rocket-1core-linux](instances/rocket-1core-linux/reproduce/README.md#licenses), [boom-4core-linux](instances/boom-4core-linux/reproduce/README.md#licenses) or [boom-4core-gpio](instances/boom-4core-gpio/reproduce/README.md#licenses).
