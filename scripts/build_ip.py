#!/usr/bin/env python3
"""
Chipyard IP Builder for Vivado
Builds a Vivado-compatible IP package from Chipyard generated Verilog.
Parses ChipTop module ports, generates component.xml, xgui TCL, and copies sources.
"""

import argparse
import os
import re
import shutil
import sys
import glob as globmod
from collections import OrderedDict

# ─── defaults ───────────────────────────────────────────────────────────────
DEFAULT_GEN_SRC = "generated-src"
DEFAULT_OUTPUT  = "build"
DEFAULT_FREQ_HZ = 100_000_000   # 100 MHz
DEFAULT_MEM_RANGE  = 0x2_0000_0000   # 8 GiB of zero-based DRAM
DEFAULT_FBUS_RANGE = 0x20_0000_0000  # 128 GiB host ingress aperture
DEFAULT_MMIO_RANGE = 0x40_0000_0000  # 38-bit master space containing the 128 GiB MMIO window
DEFAULT_FBUS_BASE  = 0              # base address for fbus memory map
DEFAULT_VENDOR     = "user.org"
DEFAULT_LIBRARY    = "user"
DEFAULT_VERSION    = "1.0"
DEFAULT_VIVADO_VER = "2023.2"
DEFAULT_NUM_READ_OUTSTANDING  = 32
DEFAULT_NUM_WRITE_OUTSTANDING = 32

SUPPORTED_FAMILIES = [
    "virtex7", "qvirtex7", "versal", "kintex7", "kintex7l",
    "qkintex7", "qkintex7l", "akintex7", "artix7", "artix7l",
    "aartix7", "qartix7", "zynq", "qzynq", "azynq",
    "spartan7", "aspartan7", "virtexu", "zynquplus",
    "virtexuplus", "virtexuplusHBM", "virtexuplus58g",
    "kintexuplus", "artixuplus", "kintexu",
]

# ─── port parsing ───────────────────────────────────────────────────────────

def parse_chiptop_ports(sv_path):
    """Parse the ChipTop module declaration to extract port info."""
    with open(sv_path) as f:
        text = f.read()

    # Extract module declaration block
    m = re.search(r'module\s+ChipTop\s*\((.*?)\);', text, re.DOTALL)
    if not m:
        sys.exit(f"ERROR: Could not find 'module ChipTop(...)' in {sv_path}")

    body = m.group(1)
    ports = []
    # Match lines like: output [7:0]  axi4_fbus_0_bits_aw_bits_id,
    pat = re.compile(
        r'(input|output)\s+'
        r'(?:\[(\d+):(\d+)\]\s+)?'
        r'(\w+)',
        re.MULTILINE,
    )
    for match in pat.finditer(body):
        direction = match.group(1)
        left  = int(match.group(2)) if match.group(2) is not None else None
        right = int(match.group(3)) if match.group(3) is not None else None
        name  = match.group(4)
        ports.append({
            "name": name,
            "direction": direction,
            "left": left,
            "right": right,
        })
    return ports

# ─── AXI signal mapping ────────────────────────────────────────────────────

AXI_LOGICAL_MAP = {
    "aw_ready":     "AWREADY",
    "aw_valid":     "AWVALID",
    "aw_bits_id":   "AWID",
    "aw_bits_addr": "AWADDR",
    "aw_bits_len":  "AWLEN",
    "aw_bits_size": "AWSIZE",
    "aw_bits_burst":"AWBURST",
    "aw_bits_lock": "AWLOCK",
    "aw_bits_cache":"AWCACHE",
    "aw_bits_prot": "AWPROT",
    "aw_bits_qos":  "AWQOS",
    "w_ready":      "WREADY",
    "w_valid":      "WVALID",
    "w_bits_data":  "WDATA",
    "w_bits_strb":  "WSTRB",
    "w_bits_last":  "WLAST",
    "b_ready":      "BREADY",
    "b_valid":      "BVALID",
    "b_bits_id":    "BID",
    "b_bits_resp":  "BRESP",
    "ar_ready":     "ARREADY",
    "ar_valid":     "ARVALID",
    "ar_bits_id":   "ARID",
    "ar_bits_addr": "ARADDR",
    "ar_bits_len":  "ARLEN",
    "ar_bits_size": "ARSIZE",
    "ar_bits_burst":"ARBURST",
    "ar_bits_lock": "ARLOCK",
    "ar_bits_cache":"ARCACHE",
    "ar_bits_prot": "ARPROT",
    "ar_bits_qos":  "ARQOS",
    "r_ready":      "RREADY",
    "r_valid":      "RVALID",
    "r_bits_id":    "RID",
    "r_bits_data":  "RDATA",
    "r_bits_resp":  "RRESP",
    "r_bits_last":  "RLAST",
}

def classify_ports(ports):
    """Classify ports into AXI buses and other signals."""
    axi_buses = OrderedDict()  # prefix -> {suffix -> port}
    other_ports = []

    for p in ports:
        name = p["name"]
        # Match axi4_<bus>_0_bits_<signal> or axi4_<bus>_0_clock
        m = re.match(r'(axi4_\w+?)_0_bits_(.+)', name)
        if m:
            bus_prefix = m.group(1)   # e.g. axi4_fbus, axi4_mem, axi4_mmio
            suffix = m.group(2)       # e.g. aw_bits_id
            if bus_prefix not in axi_buses:
                axi_buses[bus_prefix] = {}
            axi_buses[bus_prefix][suffix] = p
        elif name.endswith("_0_clock") and name.startswith("axi4_"):
            # axi4_xxx_0_clock - store but don't add to AXI port maps
            bus_prefix = name.replace("_0_clock", "")
            if bus_prefix not in axi_buses:
                axi_buses[bus_prefix] = {}
            axi_buses[bus_prefix]["__clock__"] = p
        else:
            other_ports.append(p)
    return axi_buses, other_ports


def is_axi_master(bus_signals):
    """Determine if an AXI bus is master or slave by checking aw_valid direction."""
    if "aw_valid" in bus_signals:
        return bus_signals["aw_valid"]["direction"] == "output"
    return False


# ─── XML generation helpers ────────────────────────────────────────────────

def xml_escape(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def port_xml(port):
    """Generate spirit:port XML for a single port."""
    name = port["name"]
    d = "out" if port["direction"] == "output" else "in"
    lines = []
    lines.append(f'      <spirit:port>')
    lines.append(f'        <spirit:name>{name}</spirit:name>')
    lines.append(f'        <spirit:wire>')
    lines.append(f'          <spirit:direction>{d}</spirit:direction>')
    if port["left"] is not None:
        lines.append(f'          <spirit:vector>')
        lines.append(f'            <spirit:left spirit:format="long">{port["left"]}</spirit:left>')
        lines.append(f'            <spirit:right spirit:format="long">{port["right"]}</spirit:right>')
        lines.append(f'          </spirit:vector>')
        tname = "std_logic_vector"
    else:
        tname = "std_logic"
    lines.append(f'          <spirit:wireTypeDefs>')
    lines.append(f'            <spirit:wireTypeDef>')
    lines.append(f'              <spirit:typeName>{tname}</spirit:typeName>')
    lines.append(f'              <spirit:viewNameRef>xilinx_anylanguagesynthesis</spirit:viewNameRef>')
    lines.append(f'              <spirit:viewNameRef>xilinx_anylanguagebehavioralsimulation</spirit:viewNameRef>')
    lines.append(f'            </spirit:wireTypeDef>')
    lines.append(f'          </spirit:wireTypeDefs>')
    lines.append(f'        </spirit:wire>')
    lines.append(f'      </spirit:port>')
    return "\n".join(lines)


def axi_portmap_xml(physical_name, logical_name):
    return f"""        <spirit:portMap>
          <spirit:logicalPort>
            <spirit:name>{logical_name}</spirit:name>
          </spirit:logicalPort>
          <spirit:physicalPort>
            <spirit:name>{physical_name}</spirit:name>
          </spirit:physicalPort>
        </spirit:portMap>"""


def generate_axi_bus_interface(bus_name, bus_prefix, signals, is_master,
                               address_range, base_address=0, freq_hz=None,
                               associated_busif=None,
                               num_read_outstanding=32,
                               num_write_outstanding=32):
    """Generate spirit:busInterface XML for an AXI bus."""
    short = bus_name  # e.g. axi4_fbus, axi4_mem, axi4_mmio
    lines = []
    lines.append(f'    <spirit:busInterface>')
    lines.append(f'      <spirit:name>{short}</spirit:name>')
    lines.append(f'      <spirit:busType spirit:vendor="xilinx.com" spirit:library="interface" spirit:name="aximm" spirit:version="1.0"/>')
    lines.append(f'      <spirit:abstractionType spirit:vendor="xilinx.com" spirit:library="interface" spirit:name="aximm_rtl" spirit:version="1.0"/>')
    if is_master:
        lines.append(f'      <spirit:master>')
        lines.append(f'        <spirit:addressSpaceRef spirit:addressSpaceRef="{short}"/>')
        lines.append(f'      </spirit:master>')
    else:
        lines.append(f'      <spirit:slave>')
        lines.append(f'        <spirit:memoryMapRef spirit:memoryMapRef="{short}"/>')
        lines.append(f'      </spirit:slave>')
    lines.append(f'      <spirit:portMaps>')

    # Add port maps for AXI signals
    for suffix, logical in AXI_LOGICAL_MAP.items():
        if suffix in signals:
            phys = f"{bus_prefix}_0_bits_{suffix}"
            lines.append(axi_portmap_xml(phys, logical))

    lines.append(f'      </spirit:portMaps>')
    lines.append(f'      <spirit:parameters>')
    lines.append(f'        <spirit:parameter>')
    lines.append(f'          <spirit:name>NUM_READ_OUTSTANDING</spirit:name>')
    lines.append(f'          <spirit:value spirit:id="BUSIFPARAM_VALUE.{short.upper()}.NUM_READ_OUTSTANDING">{num_read_outstanding}</spirit:value>')
    lines.append(f'        </spirit:parameter>')
    lines.append(f'        <spirit:parameter>')
    lines.append(f'          <spirit:name>NUM_WRITE_OUTSTANDING</spirit:name>')
    lines.append(f'          <spirit:value spirit:id="BUSIFPARAM_VALUE.{short.upper()}.NUM_WRITE_OUTSTANDING">{num_write_outstanding}</spirit:value>')
    lines.append(f'        </spirit:parameter>')
    lines.append(f'      </spirit:parameters>')
    lines.append(f'    </spirit:busInterface>')
    return "\n".join(lines)


def generate_reset_interface(name):
    return f"""    <spirit:busInterface>
      <spirit:name>{name}</spirit:name>
      <spirit:busType spirit:vendor="xilinx.com" spirit:library="signal" spirit:name="reset" spirit:version="1.0"/>
      <spirit:abstractionType spirit:vendor="xilinx.com" spirit:library="signal" spirit:name="reset_rtl" spirit:version="1.0"/>
      <spirit:slave/>
      <spirit:portMaps>
        <spirit:portMap>
          <spirit:logicalPort>
            <spirit:name>RST</spirit:name>
          </spirit:logicalPort>
          <spirit:physicalPort>
            <spirit:name>{name}</spirit:name>
          </spirit:physicalPort>
        </spirit:portMap>
      </spirit:portMaps>
      <spirit:parameters>
        <spirit:parameter>
          <spirit:name>POLARITY</spirit:name>
          <spirit:value spirit:id="BUSIFPARAM_VALUE.{name.upper()}.POLARITY">ACTIVE_HIGH</spirit:value>
        </spirit:parameter>
      </spirit:parameters>
    </spirit:busInterface>"""


def generate_clock_interface(name, freq_hz, associated_busif=""):
    return f"""    <spirit:busInterface>
      <spirit:name>{name}</spirit:name>
      <spirit:busType spirit:vendor="xilinx.com" spirit:library="signal" spirit:name="clock" spirit:version="1.0"/>
      <spirit:abstractionType spirit:vendor="xilinx.com" spirit:library="signal" spirit:name="clock_rtl" spirit:version="1.0"/>
      <spirit:slave/>
      <spirit:portMaps>
        <spirit:portMap>
          <spirit:logicalPort>
            <spirit:name>CLK</spirit:name>
          </spirit:logicalPort>
          <spirit:physicalPort>
            <spirit:name>{name}</spirit:name>
          </spirit:physicalPort>
        </spirit:portMap>
      </spirit:portMaps>
      <spirit:parameters>
        <spirit:parameter>
          <spirit:name>FREQ_HZ</spirit:name>
          <spirit:value spirit:id="BUSIFPARAM_VALUE.{name.upper()}.FREQ_HZ">{freq_hz}</spirit:value>
        </spirit:parameter>
        <spirit:parameter>
          <spirit:name>ASSOCIATED_BUSIF</spirit:name>
          <spirit:value spirit:id="BUSIFPARAM_VALUE.{name.upper()}.ASSOCIATED_BUSIF">{associated_busif}</spirit:value>
        </spirit:parameter>
        <spirit:parameter>
          <spirit:name>FREQ_TOLERANCE_HZ</spirit:name>
          <spirit:value spirit:id="BUSIFPARAM_VALUE.{name.upper()}.FREQ_TOLERANCE_HZ">-1</spirit:value>
        </spirit:parameter>
      </spirit:parameters>
    </spirit:busInterface>"""


def generate_extra_clock_interface(name, freq_hz):
    """Generate clock interface for extra clocks like axi4_mem_0_clock, axi4_mmio_0_clock."""
    return f"""    <spirit:busInterface>
      <spirit:name>{name}</spirit:name>
      <spirit:busType spirit:vendor="xilinx.com" spirit:library="signal" spirit:name="clock" spirit:version="1.0"/>
      <spirit:abstractionType spirit:vendor="xilinx.com" spirit:library="signal" spirit:name="clock_rtl" spirit:version="1.0"/>
      <spirit:master/>
      <spirit:portMaps>
        <spirit:portMap>
          <spirit:logicalPort>
            <spirit:name>CLK</spirit:name>
          </spirit:logicalPort>
          <spirit:physicalPort>
            <spirit:name>{name}</spirit:name>
          </spirit:physicalPort>
        </spirit:portMap>
      </spirit:portMaps>
      <spirit:parameters>
        <spirit:parameter>
          <spirit:name>FREQ_HZ</spirit:name>
          <spirit:value spirit:id="BUSIFPARAM_VALUE.{name.upper().replace('.','_')}.FREQ_HZ">{freq_hz}</spirit:value>
        </spirit:parameter>
        <spirit:parameter>
          <spirit:name>ASSOCIATED_BUSIF</spirit:name>
          <spirit:value spirit:id="BUSIFPARAM_VALUE.{name.upper().replace('.','_')}.ASSOCIATED_BUSIF"/>
        </spirit:parameter>
      </spirit:parameters>
    </spirit:busInterface>"""


# ─── main XML builder ──────────────────────────────────────────────────────

def build_component_xml(ip_name, ports, axi_buses, other_ports, args):
    bus_interface_sections = []
    address_space_sections = []
    memory_map_sections = []

    # Determine which buses exist and their roles
    has_fbus = "axi4_fbus" in axi_buses
    has_mem  = "axi4_mem" in axi_buses
    has_mmio = "axi4_mmio" in axi_buses

    # Build the associated_busif string for clock_uncore
    busif_parts = []
    if has_fbus:
        busif_parts.append("axi4_fbus")
    if has_mem:
        busif_parts.append("axi4_mem")
    if has_mmio:
        busif_parts.append("axi4_mmio")
    associated_busif = ":".join(busif_parts)

    # --- Reset interfaces ---
    for p in other_ports:
        if p["name"] in ("jtag_reset", "reset_io"):
            bus_interface_sections.append(generate_reset_interface(p["name"]))

    # --- Clock interface ---
    if any(p["name"] == "clock_uncore" for p in other_ports):
        bus_interface_sections.append(
            generate_clock_interface("clock_uncore", args.freq_hz, associated_busif)
        )

    # --- AXI bus interfaces ---
    bus_configs = {
        "axi4_mem":  {"base": args.mem_base,  "range": args.mem_range},
        "axi4_fbus": {"base": args.fbus_base, "range": args.fbus_range},
        "axi4_mmio": {"base": args.mmio_base, "range": args.mmio_range},
    }
    for bus_prefix, signals in axi_buses.items():
        bus_name = bus_prefix  # e.g. axi4_fbus
        master = is_axi_master(signals)
        bcfg = bus_configs.get(bus_name, {"base": 0, "range": args.fbus_range})

        bus_interface_sections.append(
            generate_axi_bus_interface(
                bus_name, bus_prefix, signals, master,
                bcfg["range"], bcfg["base"],
                num_read_outstanding=args.num_read_outstanding,
                num_write_outstanding=args.num_write_outstanding,
            )
        )

        if master:
            address_space_sections.append(
                f'    <spirit:addressSpace>\n'
                f'      <spirit:name>{bus_name}</spirit:name>\n'
                f'      <spirit:range spirit:format="long">{bcfg["range"]}</spirit:range>\n'
                f'      <spirit:width spirit:format="long">64</spirit:width>\n'
                f'    </spirit:addressSpace>'
            )
        else:
            memory_map_sections.append(
                f'    <spirit:memoryMap>\n'
                f'      <spirit:name>{bus_name}</spirit:name>\n'
                f'      <spirit:addressBlock>\n'
                f'        <spirit:name>core</spirit:name>\n'
                f'        <spirit:baseAddress spirit:format="long">{bcfg["base"]}</spirit:baseAddress>\n'
                f'        <spirit:range spirit:format="long">{bcfg["range"]}</spirit:range>\n'
                f'        <spirit:width spirit:format="long">64</spirit:width>\n'
                f'      </spirit:addressBlock>\n'
                f'    </spirit:memoryMap>'
            )

    # Collect all source file names (just .sv and .v from gen-collateral)
    src_files = sorted(args._sv_files)

    # Build file entries
    file_entries = []
    for sf in src_files:
        ext = os.path.splitext(sf)[1]
        if ext == ".sv":
            ftype = "systemVerilogSource"
        else:
            ftype = "verilogSource"
        file_entries.append(
            f'      <spirit:file>\n'
            f'        <spirit:name>src/{sf}</spirit:name>\n'
            f'        <spirit:fileType>{ftype}</spirit:fileType>\n'
            f'        <spirit:userFileType>IMPORTED_FILE</spirit:userFileType>\n'
            f'      </spirit:file>'
        )

    # Port definitions
    port_defs = []
    for p in ports:
        port_defs.append(port_xml(p))

    # Families
    family_xml = "\n".join(
        f'        <xilinx:family xilinx:lifeCycle="Production">{f}</xilinx:family>'
        for f in SUPPORTED_FAMILIES
    )

    xgui_name = f"{ip_name}_v{args.ip_version.replace('.','_')}"
    component_name = f"ChipTop_v{args.ip_version.replace('.','_')}"

    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<spirit:component xmlns:xilinx="http://www.xilinx.com" xmlns:spirit="http://www.spiritconsortium.org/XMLSchema/SPIRIT/1685-2009" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <spirit:vendor>{args.vendor}</spirit:vendor>
  <spirit:library>{args.library}</spirit:library>
  <spirit:name>{ip_name}</spirit:name>
  <spirit:version>{args.ip_version}</spirit:version>
  <spirit:busInterfaces>
{chr(10).join(bus_interface_sections)}
  </spirit:busInterfaces>
  <spirit:addressSpaces>
{chr(10).join(address_space_sections)}
  </spirit:addressSpaces>
  <spirit:memoryMaps>
{chr(10).join(memory_map_sections)}
  </spirit:memoryMaps>
  <spirit:model>
    <spirit:views>
      <spirit:view>
        <spirit:name>xilinx_anylanguagesynthesis</spirit:name>
        <spirit:displayName>Synthesis</spirit:displayName>
        <spirit:envIdentifier>:vivado.xilinx.com:synthesis</spirit:envIdentifier>
        <spirit:language>SystemVerilog</spirit:language>
        <spirit:modelName>ChipTop</spirit:modelName>
        <spirit:fileSetRef>
          <spirit:localName>xilinx_anylanguagesynthesis_view_fileset</spirit:localName>
        </spirit:fileSetRef>
      </spirit:view>
      <spirit:view>
        <spirit:name>xilinx_anylanguagebehavioralsimulation</spirit:name>
        <spirit:displayName>Simulation</spirit:displayName>
        <spirit:envIdentifier>:vivado.xilinx.com:simulation</spirit:envIdentifier>
        <spirit:language>SystemVerilog</spirit:language>
        <spirit:modelName>ChipTop</spirit:modelName>
        <spirit:fileSetRef>
          <spirit:localName>xilinx_anylanguagebehavioralsimulation_view_fileset</spirit:localName>
        </spirit:fileSetRef>
      </spirit:view>
      <spirit:view>
        <spirit:name>xilinx_xpgui</spirit:name>
        <spirit:displayName>UI Layout</spirit:displayName>
        <spirit:envIdentifier>:vivado.xilinx.com:xgui.ui</spirit:envIdentifier>
        <spirit:fileSetRef>
          <spirit:localName>xilinx_xpgui_view_fileset</spirit:localName>
        </spirit:fileSetRef>
      </spirit:view>
    </spirit:views>
    <spirit:ports>
{chr(10).join(port_defs)}
    </spirit:ports>
  </spirit:model>
  <spirit:fileSets>
    <spirit:fileSet>
      <spirit:name>xilinx_anylanguagesynthesis_view_fileset</spirit:name>
{chr(10).join(file_entries)}
    </spirit:fileSet>
    <spirit:fileSet>
      <spirit:name>xilinx_anylanguagebehavioralsimulation_view_fileset</spirit:name>
{chr(10).join(file_entries)}
    </spirit:fileSet>
    <spirit:fileSet>
      <spirit:name>xilinx_xpgui_view_fileset</spirit:name>
      <spirit:file>
        <spirit:name>xgui/{xgui_name}.tcl</spirit:name>
        <spirit:fileType>tclSource</spirit:fileType>
        <spirit:userFileType>XGUI_VERSION_2</spirit:userFileType>
      </spirit:file>
    </spirit:fileSet>
  </spirit:fileSets>
  <spirit:description>{xgui_name}</spirit:description>
  <spirit:parameters>
    <spirit:parameter>
      <spirit:name>Component_Name</spirit:name>
      <spirit:value spirit:resolve="user" spirit:id="PARAM_VALUE.Component_Name" spirit:order="1">{component_name}</spirit:value>
    </spirit:parameter>
  </spirit:parameters>
  <spirit:vendorExtensions>
    <xilinx:coreExtensions>
      <xilinx:supportedFamilies>
{family_xml}
      </xilinx:supportedFamilies>
      <xilinx:taxonomies>
        <xilinx:taxonomy>/UserIP</xilinx:taxonomy>
      </xilinx:taxonomies>
      <xilinx:displayName>{xgui_name}</xilinx:displayName>
      <xilinx:definitionSource>package_project</xilinx:definitionSource>
      <xilinx:coreRevision>1</xilinx:coreRevision>
    </xilinx:coreExtensions>
    <xilinx:packagingInfo>
      <xilinx:xilinxVersion>{args.vivado_version}</xilinx:xilinxVersion>
      <xilinx:targetDRCs>
        <xilinx:targetDRC xilinx:tool="ipi">
          <xilinx:targetDRCOption xilinx:name="ignore_freq_hz" xilinx:value="true"/>
        </xilinx:targetDRC>
      </xilinx:targetDRCs>
    </xilinx:packagingInfo>
  </spirit:vendorExtensions>
</spirit:component>
"""
    return xml


def generate_xgui_tcl(ip_name, version):
    v = version.replace(".", "_")
    return f"""# Definitional proc to organize widgets for parameters.
proc init_gui {{ IPINST }} {{
  ipgui::add_param $IPINST -name "Component_Name"
  #Adding Page
  ipgui::add_page $IPINST -name "Page 0"


}}

"""


def generate_chiptop_xgui_tcl():
    return """# Definitional proc to organize widgets for parameters.
proc init_gui { IPINST } {
  ipgui::add_param $IPINST -name "Component_Name"
  #Adding Page
  ipgui::add_page $IPINST -name "Page 0"


}

"""


# ─── main ──────────────────────────────────────────────────────────────────

def list_configs(gen_src_dir):
    configs = []
    for d in sorted(os.listdir(gen_src_dir)):
        full = os.path.join(gen_src_dir, d)
        if os.path.isdir(full) and d.startswith("chipyard.harness.TestHarness."):
            chiptop = os.path.join(full, "gen-collateral", "ChipTop.sv")
            if os.path.exists(chiptop):
                configs.append(d)
    return configs


def interactive_select(configs):
    print("\n╔══════════════════════════════════════════════════════════╗")
    print("║          Chipyard IP Builder - Config Selection         ║")
    print("╠══════════════════════════════════════════════════════════╣")
    for i, c in enumerate(configs, 1):
        short = c.replace("chipyard.harness.TestHarness.", "")
        print(f"║  [{i:2d}] {short:<50s} ║")
    print("╚══════════════════════════════════════════════════════════╝")

    while True:
        try:
            choice = input("\nSelect configuration [1-{}]: ".format(len(configs)))
            idx = int(choice) - 1
            if 0 <= idx < len(configs):
                return configs[idx]
        except (ValueError, EOFError):
            pass
        print("Invalid selection, try again.")


def default_config():
    """Return the default configuration dictionary."""
    return {
        "src_dir": None,
        "ip_name": None,
        "ip_version": DEFAULT_VERSION,
        "output": None,
        "clock": {
            "freq_hz": DEFAULT_FREQ_HZ,
        },
        "axi4_mem": {
            "base":  "0x0",
            "range": f"0x{DEFAULT_MEM_RANGE:x}",
        },
        "axi4_fbus": {
            "base":  f"0x{DEFAULT_FBUS_BASE:x}",
            "range": f"0x{DEFAULT_FBUS_RANGE:x}",
        },
        "axi4_mmio": {
            "base":  "0x0",
            "range": f"0x{DEFAULT_MMIO_RANGE:x}",
        },
        "axi": {
            "num_read_outstanding": DEFAULT_NUM_READ_OUTSTANDING,
            "num_write_outstanding": DEFAULT_NUM_WRITE_OUTSTANDING,
        },
        "packaging": {
            "vendor": DEFAULT_VENDOR,
            "library": DEFAULT_LIBRARY,
            "vivado_version": DEFAULT_VIVADO_VER,
        },
    }


def load_config(path):
    """Load a JSON config file and merge with defaults."""
    import json
    cfg = default_config()
    with open(path) as f:
        user = json.load(f)

    # Merge top-level scalars
    for key in ("src_dir", "ip_name", "ip_version", "output"):
        if key in user:
            cfg[key] = user[key]
    # Merge nested dicts
    for section in ("clock", "axi4_mem", "axi4_fbus", "axi4_mmio", "axi", "packaging"):
        if section in user and isinstance(user[section], dict):
            cfg[section].update(user[section])
    return cfg


def cfg_to_args(cfg):
    """Convert config dict into an argparse-like namespace for the build functions."""
    ns = argparse.Namespace()
    ns.src_dir      = cfg["src_dir"]
    ns.ip_name      = cfg["ip_name"]
    ns.ip_version   = cfg["ip_version"]
    ns.output       = cfg["output"]
    ns.freq_hz      = int(cfg["clock"]["freq_hz"])
    ns.mem_base     = int(str(cfg["axi4_mem"]["base"]), 0)
    ns.mem_range    = int(str(cfg["axi4_mem"]["range"]), 0)
    ns.fbus_base    = int(str(cfg["axi4_fbus"]["base"]), 0)
    ns.fbus_range   = int(str(cfg["axi4_fbus"]["range"]), 0)
    ns.mmio_base    = int(str(cfg["axi4_mmio"]["base"]), 0)
    ns.mmio_range   = int(str(cfg["axi4_mmio"]["range"]), 0)
    ns.num_read_outstanding  = int(cfg["axi"]["num_read_outstanding"])
    ns.num_write_outstanding = int(cfg["axi"]["num_write_outstanding"])
    ns.vendor         = cfg["packaging"]["vendor"]
    ns.library        = cfg["packaging"]["library"]
    ns.vivado_version = cfg["packaging"]["vivado_version"]
    return ns


def main():
    import json

    parser = argparse.ArgumentParser(
        description="Build Vivado IP from Chipyard generated Verilog",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Generate a default config file, edit it, then build
  %(prog)s --init-config my_rocket.json
  %(prog)s my_rocket.json

  # List available configurations in generated-src
  %(prog)s --list /path/to/generated-src

  # Dry run - preview without creating files
  %(prog)s my_rocket.json --dry-run
        """,
    )

    parser.add_argument("config_file", nargs="?", default=None,
                        help="JSON configuration file (see --init-config)")
    parser.add_argument("--init-config", metavar="FILE",
                        help="Generate a default config file and exit")
    parser.add_argument("--list", metavar="GEN_SRC_DIR", nargs="?",
                        const=DEFAULT_GEN_SRC, default=None,
                        help="List available configurations in a generated-src directory and exit "
                             f"(default: {DEFAULT_GEN_SRC})")
    parser.add_argument("--dry-run", action="store_true",
                        help="Print what would be done without creating files")
    parser.add_argument("--no-copy-src", action="store_true",
                        help="Don't copy source files (only generate component.xml and xgui)")

    cli_args = parser.parse_args()

    # --- init-config: generate template and exit ---
    if cli_args.init_config:
        cfg = default_config()
        path = cli_args.init_config
        with open(path, "w") as f:
            json.dump(cfg, f, indent=2)
            f.write("\n")
        print(f"Default config written to: {path}")
        print(f"Edit it, then run:  python3 build_ip.py {path}")
        return

    # --- list ---
    if cli_args.list is not None:
        gen_src = cli_args.list
        if not os.path.isdir(gen_src):
            sys.exit(f"ERROR: directory not found: {gen_src}")
        configs = list_configs(gen_src)
        if not configs:
            sys.exit(f"ERROR: No configurations found in {gen_src}")
        print("Available configurations:")
        for c in configs:
            short = c.replace("chipyard.harness.TestHarness.", "")
            full_path = os.path.join(gen_src, c)
            print(f"  {full_path}")
        return

    # --- load config ---
    if not cli_args.config_file:
        sys.exit("ERROR: A JSON config file is required.\n"
                 "  Generate one with:  python3 build_ip.py --init-config my_ip.json\n"
                 "  List configs with:  python3 build_ip.py --list [generated-src dir]")

    if not os.path.exists(cli_args.config_file):
        sys.exit(f"ERROR: Config file not found: {cli_args.config_file}")
    cfg = load_config(cli_args.config_file)
    args = cfg_to_args(cfg)

    # --- resolve src_dir ---
    if not args.src_dir:
        sys.exit("ERROR: 'src_dir' is required in the config file.\n"
                 "  Set it to the path of a Chipyard config directory, e.g.:\n"
                 "  \"src_dir\": \"/path/to/generated-src/chipyard.harness.TestHarness.RocketQuadConfig\"")

    config_dir = args.src_dir
    if not os.path.isdir(config_dir):
        sys.exit(f"ERROR: src_dir not found: {config_dir}")

    gen_collateral = os.path.join(config_dir, "gen-collateral")
    chiptop_sv = os.path.join(gen_collateral, "ChipTop.sv")

    # Derive a short name from the directory name
    dir_name = os.path.basename(config_dir.rstrip("/"))
    short_name = dir_name.replace("chipyard.harness.TestHarness.", "")
    print(f"\nSource: {config_dir}")
    print(f"Config: {short_name}")

    if not os.path.exists(chiptop_sv):
        sys.exit(f"ERROR: ChipTop.sv not found in {gen_collateral}")

    if args.output is None:
        args.output = os.path.join(DEFAULT_OUTPUT, args.ip_name)

    # --- parse ports ---
    print(f"Parsing ChipTop ports from {chiptop_sv}...")
    ports = parse_chiptop_ports(chiptop_sv)
    print(f"  Found {len(ports)} ports")

    axi_buses, other_ports = classify_ports(ports)
    print(f"  AXI buses: {', '.join(axi_buses.keys())}")
    for bus_name, signals in axi_buses.items():
        master = is_axi_master(signals)
        role = "MASTER" if master else "SLAVE"
        axi_sigs = {k: v for k, v in signals.items() if k != "__clock__"}
        print(f"    {bus_name}: {role} ({len(axi_sigs)} signals)")
    print(f"  Other ports: {', '.join(p['name'] for p in other_ports)}")

    # --- collect source files ---
    top_f = os.path.join(config_dir, f"{dir_name}.top.f")
    if os.path.exists(top_f):
        with open(top_f) as f:
            sv_file_paths = [line.strip() for line in f if line.strip() and not line.startswith("#")]
        sv_files = [os.path.basename(p) for p in sv_file_paths]
    else:
        sv_files = sorted(
            os.path.basename(f)
            for f in globmod.glob(os.path.join(gen_collateral, "*.sv"))
            + globmod.glob(os.path.join(gen_collateral, "*.v"))
        )
    extra_v = sorted(
        os.path.basename(f)
        for f in globmod.glob(os.path.join(gen_collateral, "*.v"))
    )
    sv_files.extend(extra_v)
    exclude = {"TestHarness.sv", "TestDriver.v", "SimDTM.v", "SimJTAG.v",
               "SimDRAM.v", "SimUART.v", "ClockSourceAtFreqMHz.v",
               "plusarg_reader_TestHarness_UNIQUIFIED.v"}
    sv_files = [f for f in sv_files
                if f not in exclude
                and ".model.mems." not in f
                and not f.endswith(".cc") and not f.endswith(".h")]
    seen = set()
    deduped = []
    for f in sv_files:
        if f not in seen:
            seen.add(f)
            deduped.append(f)
    sv_files = deduped
    args._sv_files = sv_files
    print(f"  Source files: {len(sv_files)}")

    # --- summary ---
    print(f"\n{'='*60}")
    print(f"IP Configuration Summary")
    print(f"{'='*60}")
    print(f"  IP Name:              {args.ip_name}")
    print(f"  IP Version:           {args.ip_version}")
    print(f"  Output:               {args.output}")
    print(f"  Frequency:            {args.freq_hz / 1e6:.1f} MHz")
    if "axi4_mem" in axi_buses:
        print(f"  axi4_mem base:        0x{args.mem_base:x}")
        print(f"  axi4_mem range:       0x{args.mem_range:x} ({args.mem_range // (1<<30)} GiB)")
    if "axi4_fbus" in axi_buses:
        print(f"  axi4_fbus base:       0x{args.fbus_base:x}")
        print(f"  axi4_fbus range:      0x{args.fbus_range:x} ({args.fbus_range // (1<<30)} GiB)")
    if "axi4_mmio" in axi_buses:
        print(f"  axi4_mmio base:       0x{args.mmio_base:x}")
        print(f"  axi4_mmio range:      0x{args.mmio_range:x} ({args.mmio_range // (1<<30)} GiB)")
    print(f"  Read outstanding:     {args.num_read_outstanding}")
    print(f"  Write outstanding:    {args.num_write_outstanding}")
    print(f"  Vendor:               {args.vendor}")
    print(f"  Library:              {args.library}")
    print(f"  Vivado:               {args.vivado_version}")
    print(f"{'='*60}")

    if cli_args.dry_run:
        print("\n[DRY RUN] No files created.")
        return

    # --- build ---
    out_src  = os.path.join(args.output, "src")
    out_xgui = os.path.join(args.output, "xgui")
    os.makedirs(out_src, exist_ok=True)
    os.makedirs(out_xgui, exist_ok=True)

    print(f"\nGenerating component.xml...")
    xml = build_component_xml(args.ip_name, ports, axi_buses, other_ports, args)
    xml_path = os.path.join(args.output, "component.xml")
    with open(xml_path, "w") as f:
        f.write(xml)
    print(f"  Written: {xml_path}")

    xgui_name = f"{args.ip_name}_v{args.ip_version.replace('.','_')}"
    xgui_path = os.path.join(out_xgui, f"{xgui_name}.tcl")
    with open(xgui_path, "w") as f:
        f.write(generate_xgui_tcl(args.ip_name, args.ip_version))
    print(f"  Written: {xgui_path}")

    chiptop_xgui_path = os.path.join(out_xgui, f"ChipTop_v{args.ip_version.replace('.','_')}.tcl")
    with open(chiptop_xgui_path, "w") as f:
        f.write(generate_chiptop_xgui_tcl())
    print(f"  Written: {chiptop_xgui_path}")

    # Also save the effective config alongside the IP for reference
    effective_cfg = default_config()
    effective_cfg["src_dir"]    = config_dir
    effective_cfg["ip_name"]    = args.ip_name
    effective_cfg["ip_version"] = args.ip_version
    effective_cfg["output"]     = args.output
    effective_cfg["clock"]["freq_hz"]              = args.freq_hz
    effective_cfg["axi4_mem"]["base"]              = f"0x{args.mem_base:x}"
    effective_cfg["axi4_mem"]["range"]             = f"0x{args.mem_range:x}"
    effective_cfg["axi4_fbus"]["base"]             = f"0x{args.fbus_base:x}"
    effective_cfg["axi4_fbus"]["range"]            = f"0x{args.fbus_range:x}"
    effective_cfg["axi4_mmio"]["base"]             = f"0x{args.mmio_base:x}"
    effective_cfg["axi4_mmio"]["range"]            = f"0x{args.mmio_range:x}"
    effective_cfg["axi"]["num_read_outstanding"]   = args.num_read_outstanding
    effective_cfg["axi"]["num_write_outstanding"]  = args.num_write_outstanding
    effective_cfg["packaging"]["vendor"]           = args.vendor
    effective_cfg["packaging"]["library"]          = args.library
    effective_cfg["packaging"]["vivado_version"]   = args.vivado_version
    cfg_path = os.path.join(args.output, "build_config.json")
    with open(cfg_path, "w") as f:
        json.dump(effective_cfg, f, indent=2)
        f.write("\n")
    print(f"  Written: {cfg_path}")

    if not cli_args.no_copy_src:
        print(f"\nCopying {len(sv_files)} source files...")
        copied = 0
        for sf in sv_files:
            src = os.path.join(gen_collateral, sf)
            dst = os.path.join(out_src, sf)
            if os.path.exists(src):
                shutil.copy2(src, dst)
                copied += 1
            else:
                print(f"  WARNING: {sf} not found in gen-collateral, skipping")
        print(f"  Copied {copied}/{len(sv_files)} files")
    else:
        print("\nSkipping source file copy (--no-copy-src)")

    print(f"\nIP package created at: {args.output}")
    print(f"Add this directory to your Vivado IP repository paths to use it.")


if __name__ == "__main__":
    main()
