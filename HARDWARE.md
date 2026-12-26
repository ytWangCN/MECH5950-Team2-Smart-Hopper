# Hardware, calibration and decision rules

## Prototype layout

The Arduino Uno R3 uses an ATmega328P. The post supports the sensor cover separately from the scale. The bucket sits on the weighing platform. Keep the bucket, its handle and the wiring clear of the post so the entire load passes through the scale.

With the inlet at the top and the rear post at the bottom, the four optical heads run clockwise from the upper left. The center probe measures an acoustic echo. The load cell sits below the bucket.

| Channel | Part | Signal connection | Nominal point in mm |
|---|---|---|---|
| Multiplexer | PCA9548A at 0x70 | Uno A4 SDA and A5 SCL, 100 kHz | — |
| CH2 | VL53L0X at 0x29 | Multiplexer channel 2 | (−35, −35) |
| CH3 | VL53L0X at 0x29 | Multiplexer channel 3 | (+35, −35) |
| CH4 | VL53L0X at 0x29 | Multiplexer channel 4 | (+35, +35) |
| CH5 | VL53L0X at 0x29 | Multiplexer channel 5 | (−35, +35) |
| Center | HC-SR04 | D4 TRIG, D5 ECHO | (0, 0) |
| Mass | Scale and HX711 | D2 DOUT, D3 SCK | Below the platform |

Coordinates refer to the nominal center of a 200 × 200 mm cross section. Positive y points toward the post. The table specifies signal wiring for the tested modules. Check each breakout's supply, logic levels, common ground and external I²C pull-ups against its own markings and documentation before connection. The ultrasonic probe requires a gas path. Testing used air under terrestrial gravity.

## Build the sketch

The project uses the Arduino AVR Boards core and the bundled VL53L0X driver. In Arduino IDE, open [LiveHopper.ino](firmware/LiveHopper/LiveHopper.ino) and select **Arduino Uno**. Use **Verify** to compile. Alternatively, use Arduino CLI with the AVR core installed.

```sh
arduino-cli compile --fqbn arduino:avr:uno firmware/LiveHopper
```

The sketch was checked with Arduino CLI 1.5.1 and Arduino AVR Boards 1.8.6. The compiled application used 10,760 bytes of flash and 522 bytes of global RAM. Compilation leaves the connected board unchanged. Uploading replaces its current sketch. For the original flashed Uno, go directly to [live mode](README.md#connect-the-prototype).

## Serial protocol

The firmware sends ASCII records at 115200 baud, 8N1. Each record ends in CRLF. The host sends no commands. Opening the port may restart the Uno. Startup clears old windows and retains the calibration constants.

| Example from the capture | Meaning |
|---|---|
| `HOPPER,1` | Start of a new data stream |
| `I,1053,267,301,283,264` | End of a four-head scan in Uno milliseconds, then CH2 through CH5 in mm |
| `U,845,1324` | Trigger time in ms and echo pulse width in µs |
| `W,844,-82078` | Data-ready time in ms and signed 24-bit count |

Only one optical head emits at a time. Each gets a 40 ms timing budget. The Uno polls the HX711 and the HC-SR04 during waits. Trigger separation is at least 65 ms. The HX711 uses channel A with gain 128. It clocks out 24 data bits and receives a 25th pulse to select the next conversion.

A lowercase `x` marks an invalid value. Keep it missing. The Python receiver expires optical, echo and mass data after 550, 220 and 270 ms respectively. A gap over 800 ms or a backward jump in the Uno clock starts new windows. The dashboard clears the session after 1.2 s without accepted messages.

## Calibration and thresholds

The installed empty distances E for CH2, CH3, CH4, CH5 and the center are 267, 301, 281, 268 and 227.066 mm. For an echo width t in µs, the center distance is 0.1715t mm. Local height is E minus the current distance. Negative residuals remain visible. The separate ground-reference transform in `settings.json` is a diagnostic calculation only.

The effective depth is 180 mm. The full line is 0.85 × 180 = 153 mm above the inner floor. The five corresponding maximum distances are 114, 148, 128, 115 and 74.066 mm. Usable ranges must lie within 50–600 mm and no farther than 30 mm beyond their empty baseline. For a flat target above 177.066 mm the center range would fall below the 50 mm gate. High piles can therefore require review even when much of the bucket is full.

1. **Wait for stability.** Startup or an adjacent valid change greater than 30 mm or 35 g starts a 500 ms hold.
2. **Check the mass.** Accept six counts spanning at most 700 ms with a mass range up to 35 g and median mass at least −70 g. For median count N, compute `m = (N + 82967) × 203 / 44535` g. The bounds are `L = max(0, m − 70)` and `U = max(0, m + 70) / 0.97`. If L reaches 6000 g, advise `OFFLOAD` with trigger `MASS` regardless of surface height.
3. **Confirm the level.** Each optical channel votes only when both of its last two valid consecutive scans reach 153 mm. At least three of the same four channels must vote. Take the median of their per-channel two-scan medians. The center must reach 153 mm and agree within 30 mm. Of the last five pings spanning at most 500 ms, at least four must be usable. The center uses their median distance and requires 1.4826 times the median absolute deviation to be at most 8 mm. Confirmation gives `OFFLOAD` with trigger `LEVEL` unless mass already took priority.
4. **Permit continued loading or request review.** `AVAILABLE` requires all four optical channels below threshold in both scans and a valid U below 6000 g. This branch does not require an echo. Other unresolved cases yield `RECHECK`.

The original scale setup used an empty tare and a nominal 203 g phone. The first phone run was excluded because the handle touched the support. The retest yielded a span of 44,535 counts. The 70 g margin and 3% load bypass are engineering assumptions. No high-load calibration establishes their accuracy near 6 kg. For a new installation, measure each empty baseline again, retare and check against independent reference loads before interpreting output.

The dashboard draws a 5 mm grid using inverse-square distance weights from valid sites. It requires three noncollinear sites. The optical mean clips four heights to 0–180 mm. The plotted surface clips to 0–210 mm. Both are for display. Five local heights cannot determine hidden voids, corner piles or true volume. Neither the captured startup trace nor the simulated decision tests establish physical full-bin accuracy.
