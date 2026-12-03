package chipyard

import org.chipsalliance.cde.config.Config

class BoomGPIOConfig extends Config(
  new freechips.rocketchip.subsystem.WithDefaultSlavePort ++
  new chipyard.harness.WithSerialTLTiedOff ++
  new chipyard.config.WithUniformBusFrequencies(100) ++
  new chipyard.clocking.WithPassthroughClockGenerator ++

  // Boot timing outputs: rocket_boot_start rises when hart 0 leaves the boot
  // ROM's WFI after MSIP; GPIO bit 0 is raised by /init at boot completion.
  new chipyard.iobinders.WithRocketBootStartPunchthrough ++
  new chipyard.iobinders.WithGPIOPunchthrough ++
  new chipyard.config.WithGPIO(address = 0x10010000L, width = 1) ++

  new freechips.rocketchip.subsystem.WithExtMemSize(BigInt(6L) << 30) ++

  // Strip unnecessary peripherals for FPGA bare-metal test build
  new chipyard.config.WithNoDebug ++                       // remove debug module — eliminates LUT on FPGA clock tree (TIMING-14)
  new testchipip.serdes.WithNoSerialTL ++                  // remove SerialTL — large SerDes+clock recovery logic, unused (already tied off)
  new testchipip.boot.WithNoCustomBootPin ++               // remove custom boot pin — not needed with fixed boot ROM
  new freechips.rocketchip.subsystem.WithoutTLMonitors ++
  new boom.v3.common.WithNMediumBooms(4) ++
  new chipyard.config.WithSystemBusWidth(128) ++

  new freechips.rocketchip.subsystem.WithInclusiveCache(outerLatencyCycles = 64) ++
  new chipyard.config.AbstractConfig)
