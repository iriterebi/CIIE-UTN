# Serial Scraper

ROS 2 node that owns the serial connection to the Arduino. It handles both directions:

- **Arduino → agent:** reads serial lines and publishes one JSON `MruvTelemetry` snapshot per line to `/inorbit/custom_data` (or `modo=… pwm=… velocidad=… pwm_disparo=…` with `DATA_FORMAT=keyvalue`, for InOrbit; empty fields are omitted). The firmware identifies itself with `robot=<code>` on boot; if the node misses it, it sends the `robot` query 3 s after opening the port and every 5 s until it gets a code. The node then publishes as JSON `KnownCapabilities` the commands that `robots.toml` defines for that code (`ROBOTS_FILE` points to another file). Until it has a code, or if the code is not in `robots.toml`, it publishes `UnknownCapabilities` and the agent rejects every command. An invalid `robots.toml` stops the node at startup. Firmware rejections (`error=<command>:<reason>`) and commands the firmware did not announce are published as JSON `CommandRejected`, which the agent forwards to the UI; successful `ack=` lines are ignored.
- **Agent → Arduino:** subscribes to `/inorbit/custom_command` (JSON `RobotCommand` / `CapabilitiesRequest`, see `packages/contract`) and writes the translated command to serial.

## 1. Find your serial port

Plug in your device, then run:

```bash
ls /dev/tty*
```

Common names:
- `/dev/ttyUSB0` — USB-to-serial adapters (FTDI, CH340, etc.)
- `/dev/ttyACM0` — Arduino and similar USB CDC devices
- `/dev/ttyS0`   — built-in RS232 ports

To confirm which one is yours, check before and after plugging in:
```bash
dmesg | tail -20
```
Look for a line like `usb ... now attached to ttyUSB0`.

## 2. Configure

```bash
cp .env.example .env
```

Edit `.env`:

```
SERIAL_PORT=/dev/ttyUSB0   # port from step 1
BAUD_RATE=9600              # must match your Arduino sketch
```

## 3. Run

```bash
source /opt/ros/humble/setup.bash
python3 scraper.py
```

> Do not run `listener.py` at the same time — both nodes open the same serial port.
