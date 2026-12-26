# Five-Point Ranging and Load Sensing for Smart Hopper Unloading

**HKUST MECH5950 · Fall 2026 · Team 2**  
Yi Liang, Yitong Wang, Xubo Luo, and Zhen Wang

This prototype answers two questions independently. Has the material reached the height limit at several sites? Is the hopper carrying too much mass? An Arduino Uno streams four optical ranges, one ultrasonic echo and one load-cell count stream to a local web monitor. The monitor recommends an action. It has no motor or gate control.

## Replay a bench run

Use Python 3.11 or 3.12 and a modern browser. Run this command from the folder containing `server.py`. Replay uses only the Python standard library and local files.

```sh
python3 -B server.py --replay qa/first.log --port 5951
```

Open [the dashboard](http://127.0.0.1:5951/). On Windows, use `py -3` in place of `python3`. If a port is occupied, choose a different port and follow the URL printed in the terminal.

1. Look for the **Replay** banner. The recorded session moves from **Hold** to **Available**, with six valid inputs. It loops about every 6.6 seconds. Each loop resets the chart and export buffer.
2. Choose **Top** to see the five nominal sampling sites. Choose **3D** and drag the view to inspect the estimate. The darker area extends beyond the measurement polygon.
3. Open **Decision rules** or select **Export CSV**. The export samples the current session at approximately 4 Hz. Its time columns use the host clock and the Uno clock. The original serial capture in [qa/first.log](qa/first.log) has the full message sequence.
4. Stop the server with Ctrl+C. It listens only on the local loopback interface.

To check the capture without a browser, run the following command.

```sh
python3 -B tests/check_capture.py
```

The 16 December 2026 capture starts at Uno time 844 ms. The first `AVAILABLE` decision occurs at 1366 ms, 522 ms later. This interval excludes boot and display time. It describes this one recording.

| Stream | Records | Median interval |
|---|---:|---:|
| Four-channel optical scan | 31 | 207.5 ms |
| Center echo | 100 | 65 ms |
| Load-cell conversion | 75 | 88 ms |

The recording covers startup and a low-load condition. The software tests supply the high-load, full-level and fault cases separately.

## Run the tests

```sh
python3 -B -m unittest discover -s tests -v
node tests/surface.test.cjs
python3 -B tests/parity.py
```

The first command runs 25 Python tests without hardware. The next two require Node.js, with no npm packages. The surface test checks exact values at the sites, interpolation bounds and degenerate site layouts. The parity test compares Python against the standalone JavaScript decision engine from the original Mac implementation. The test covers 207 captured lines, 2,784 simulated lines and 2,535 additional mixed inputs, including resets and malformed packets. The expected result is identical decisions and snapshots for all 5,526 inputs. The JavaScript reference is included for comparison only. The dashboard uses Python for decisions.

## Connect the prototype

The [hardware and protocol guide](HARDWARE.md) describes the connections, marker orientation, Arduino build and calibration. Recheck the assembly and calibration on any other rig. The 6 kg setting is a software threshold. We have no verified mechanical load rating for the complete assembly.

Live mode requires pySerial 3.5 and an Uno running [LiveHopper](firmware/LiveHopper/LiveHopper.ino). From the repository root, create a virtual environment, install the single live-mode dependency and identify the serial port.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m serial.tools.list_ports -v
```

On Windows PowerShell, create the environment with `py -3 -m venv .venv` and activate it with `.\.venv\Scripts\Activate.ps1`. Close other serial monitors. Replace the example port with the port you identified.

```sh
python -B server.py --device /dev/ttyACM0 --port 5950
```

Open [the live monitor](http://127.0.0.1:5950/). Typical port names include `/dev/cu.usbmodem…` on macOS and `COM4` on Windows. The server can also select a USB serial number through the local environment variable `HOPPER_SERIAL` instead of `--device`. The distributed settings leave the serial number blank. Keep board identifiers out of commits.

## Inspect the implementation

| File | What to look for |
|---|---|
| [LiveHopper.ino](firmware/LiveHopper/LiveHopper.ino) | Bus isolation, sequential ranging, echo timing and signed HX711 counts |
| [settings.json](settings.json) | Installed baselines, scale factors and decision thresholds |
| [fusion.py](fusion.py) | Time windows, per-channel votes, mass bounds and decision priority |
| [server.py](server.py) | Serial ownership, replay timing, local HTTP endpoints and CSV fields |
| [static/app.js](static/app.js) and [static/surface.js](static/surface.js) | Readout, diagnosis and the five-point surface display |
| [reference/Fusion.js](reference/Fusion.js) | Standalone implementation used in parity tests |
| [tests/](tests/) | Recording checks, synthetic boundary cases and cross-language checks |

## Scope and attribution

This source distribution contains the firmware, the portable browser monitor and a short original trace. The English release translates labels and CSV headings, adds explicit device selection and removes the original board identifier. It keeps the original calibration and voting logic. The standalone Mac application, compiled firmware, board backups and personal device settings are outside this package.

The modified VL53L0X driver retains its [Pololu and STMicroelectronics notices](firmware/LiveHopper/LICENSE.txt). Those notices apply to the driver. This package does not assign a separate license to the team's original code.
