package local.beacondesk.ranger

import android.content.Context
import android.ranging.RangingCapabilities
import android.ranging.RangingManager

/**
 * UNVERIFIED. Everything that touches android.ranging is in this file, written from memory and
 * never compiled. It only asks what the phone can do; no ranging session is started.
 */
interface RangingQuery {
    fun query(result: (Set<Method>, String) -> Unit)
}

class PlatformRanging(private val context: Context) : RangingQuery {
    override fun query(result: (Set<Method>, String) -> Unit) {
        try {
            val manager = context.getSystemService(RangingManager::class.java)
            if (manager == null) {
                result(emptySet(), "No RangingManager on this device")
                return
            }
            manager.registerCapabilitiesCallback(context.mainExecutor) { capabilities ->
                val enabled = capabilities.technologyAvailability
                    .filterValues { it == RangingCapabilities.ENABLED }.keys
                val found = buildSet {
                    if (RangingManager.UWB in enabled) add(Method.UWB)
                    if (RangingManager.BLE_CS in enabled) add(Method.CHANNEL_SOUNDING)
                    if (RangingManager.WIFI_NAN_RTT in enabled) add(Method.RTT)
                }
                result(found, "RangingManager reports: ${found.joinToString().ifEmpty { "none" }}")
            }
        } catch (failure: RuntimeException) {
            result(emptySet(), "RangingManager query failed: check the Ranging permission")
        }
    }
}
