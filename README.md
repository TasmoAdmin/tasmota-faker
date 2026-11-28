# Tasmota Faker

Simulates the REST API of [Tasmota][0] smart plugs so you can test integrations - such as OTA firmware upgrades and power toggling - without real hardware.

Used for easy testing [TasmoAdmin][1]

## Quickstart

Install dependencies with [uv](https://docs.astral.sh/uv/):

```bash
uv sync
```

Run a single instance in the foreground:

```bash
uv run tasmota-faker run --port 5000
```

Spawn multiple instances in the background on consecutive ports:

```bash
uv run tasmota-faker start            # 1 instance on the next free port
uv run tasmota-faker start 3          # 3 instances on the next free ports
uv run tasmota-faker start 2 --start-port 5010 # mixed templates/ports: ports 5010-5011
uv run tasmota-faker status           # show tracked instances
uv run tasmota-faker stop             # stop them all
```

Instance PIDs and logs are tracked in the user state directory
('~/.local/state/tasmota-faker/' on Linux), so 'stop' and 'status' work
from any directory and across shell sessions.

Once packaged, 'pip install .' (or 'uv tool install .') exposes the same
'tasmota-faker' CLI without uv.

Write a `devices.csv` in the format TasmoAdmin expects, one row per running
instance (IP `127.0.0.1`, port = instance port):

```bash
uv run tasmota-faker dump-csv [DIRECTORY]
```

`DIRECTORY` defaults to the current directory. Device names are read live from
each instance's `Status 0` endpoint; instances that don't answer fall back to
`test-device-<instance>`. HTTP auth columns are left empty (the faker has no
auth).

## Commands

All commands are sent as the 'cmnd' query parameter of '/cm', e.g. `curl 'http://localhost:5000/cm?cmnd=Power1%20off'`.

| Command | Behavior |
| ------- | -------- |
| 'Status 0' | Returns a full status response rendered from a Jinja template, mirroring a real Tasmota device. |
| 'OtaUrl <url>' | Sets the OTA firmware URL used by subsequent 'Upgrade' commands. 'OtaUrl 1' resets it to the default. |
| 'Power<n>' | Returns the current state of relay 'n'. |
| 'Power<n> on/off/toggle' | Switches relay 'n' on, off, or toggles it ('1', '0', '2' also work). |
| 'Upgrade 1' | Simulates an OTA upgrade from the configured URL, updating the reported firmware version. |

Unknown commands return '501 Not Implemented'.

## Configuration

Environment variables:

| Variable | Default | Description |
| -------- | ------- | ----------- |
| 'INSTANCE' | 1 | Instance number, appended to the reported device name. |
| 'FIRMWARE_VERSION' | 15.0.0 | Firmware version reported before an upgrade. |
| 'UPGRADE_FIRMWARE_VERSION' | 15.2.0 | Firmware version reported after an upgrade when no version can be parsed from the OTA URL. |
| 'OTA_URL' | 'http://example.com/data/firmwares/tasmota.bin.gz' | Default OTA firmware URL. |
| 'TEMPLATE' | 'esp8285' | Status 0 template: 'esp8285' (ESP8266 family) or 'esp32' (ESP8685/ESP32 family). Set automatically by 'tasmota-faker start --template'. |

## Contributing

Install the pre-commit hooks before submitting changes:

```bash
pre-commit install
```

## License

MIT - see [LICENSE](LICENSE).

[0]: https://github.com/arendst/Tasmota
[1]: https://github.com/TasmoAdmin/TasmoAdmin
