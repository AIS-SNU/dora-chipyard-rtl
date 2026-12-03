package chipyard

import org.chipsalliance.cde.config.Config

class Boom4CoreLinuxConfig extends Config(
  new freechips.rocketchip.subsystem.WithDefaultSlavePort ++
  new chipyard.harness.WithSerialTLTiedOff ++
  new chipyard.config.WithUniformBusFrequencies(100) ++
  new chipyard.clocking.WithPassthroughClockGenerator ++
  new chipyard.iobinders.WithRegisteredAXI4MemAddressTranslation(
    addressOffset = BigInt("80000000", 16),
    externalAddressBits = 33
  ) ++
  new freechips.rocketchip.subsystem.WithExtMemSize(BigInt(8L) << 30) ++
  new freechips.rocketchip.subsystem.WithCustomMMIOPort(
    base_addr = 0x280000000L,
    base_size = 0x2000000000L,
    data_width = 256,
    id_bits = 4,
    maxXferBytes = 1024,
    executable = false
  ) ++
  new chipyard.config.WithNoDebug ++
  new testchipip.serdes.WithNoSerialTL ++
  new testchipip.boot.WithNoCustomBootPin ++
  new freechips.rocketchip.subsystem.WithoutTLMonitors ++
  new boom.v3.common.WithNMediumBooms(4) ++
  new chipyard.config.WithSystemBusWidth(128) ++
  new freechips.rocketchip.subsystem.WithInclusiveCache(outerLatencyCycles = 64) ++
  new chipyard.config.AbstractConfig)
