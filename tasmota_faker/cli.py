import csv
import json
import os
import signal
import socket
import subprocess
import sys
import time
from dataclasses import dataclass, fields
from pathlib import Path

import click
from click.core import ParameterSource
from platformdirs import user_state_dir

STATE_DIR = Path(user_state_dir('tasmota-faker'))
PID_FILE = STATE_DIR / 'instances.json'

DEFAULT_NUM_INSTANCES = 1
DEFAULT_FIRMWARE_VERSION = '15.0.0'
DEFAULT_UPGRADE_VERSION = '15.2.0'
DEFAULT_PORT = 5000


class Milliseconds(click.ParamType):
    name = 'milliseconds'

    def convert(
        self, value: object, param: click.Parameter | None, ctx: click.Context | None
    ) -> int:
        text = str(value).strip().lower()
        if text.endswith('ms'):
            text = text[:-2].strip()
        try:
            ms = int(text)
        except ValueError:
            self.fail(f'{value!r} is not a valid number of milliseconds.', param, ctx)
        if ms < 0:
            self.fail('Latency must be non-negative.', param, ctx)
        return ms


def read_instances() -> list[dict]:
    if not PID_FILE.exists():
        return []
    return json.loads(PID_FILE.read_text())


def write_instances(instances: list[dict]) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    PID_FILE.write_text(json.dumps(instances, indent=2) + '\n')


def is_running(pid: int) -> bool:
    """Check pid is alive and (where visible) actually one of our flask instances.

    PID reuse makes a bare os.kill(pid, 0) unreliable, so on systems with
    /proc we also confirm the process command line mentions flask.
    """
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    cmdline = Path(f'/proc/{pid}/cmdline')
    try:
        return 'flask' in cmdline.read_bytes().decode(errors='replace')
    except (FileNotFoundError, PermissionError):
        return True


def _port_free(port: int) -> bool:
    """Return True if nothing is bound to port."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(('0.0.0.0', port))
        except OSError:
            return False
    return True


def _find_free_block(start: int, count: int, used: set[int]) -> int | None:
    """First port >= start with `count` consecutive free ports, or None."""
    port = start
    while port + count <= 65536:
        if all(
            candidate not in used and _port_free(candidate)
            for candidate in range(port, port + count)
        ):
            return port
        port += 1
    return None


@click.group(help='Simulate Tasmota devices over the REST API.')
def cli() -> None:
    pass


@cli.command()
@click.argument('instances', type=click.IntRange(min=1), default=DEFAULT_NUM_INSTANCES)
@click.option(
    '--start-port',
    type=int,
    default=DEFAULT_PORT,
    show_default=True,
    help='Port of the first new instance; subsequent instances increment it. '
    'When not given, the first free block of ports is used.',
)
@click.option(
    '--firmware-version',
    default=DEFAULT_FIRMWARE_VERSION,
    show_default=True,
    help='Firmware version to report.',
)
@click.option(
    '--upgrade-version',
    default=DEFAULT_UPGRADE_VERSION,
    show_default=True,
    help='Version reported after an upgrade when the firmware filename has no version.',
)
@click.option(
    '--template',
    type=click.Choice(['esp8285', 'esp32']),
    default='esp8285',
    show_default=True,
    help='Device hardware template used for Status 0 responses.',
)
@click.option(
    '--latency',
    type=Milliseconds(),
    default=None,
    help='Add random artificial latency, uniformly distributed between '
    '0 and this many milliseconds per request (e.g. 5000 or 5000ms). '
    'Only applies to newly started instances.',
)
@click.pass_context
def start(
    ctx: click.Context,
    instances: int,
    start_port: int,
    firmware_version: str,
    upgrade_version: str,
    template: str,
    latency: int | None,
) -> None:
    """Spawn INSTANCES new background device instances.

    Adds to any already running instances, so you can mix parameters:
    start one esp8285 instance, then another with --template esp32.
    Unless --start-port is given, the first free block of ports is used.
    """
    running = [e for e in read_instances() if is_running(e['pid'])]

    used_ports = {e['port'] for e in running}
    if ctx.get_parameter_source('start_port') == ParameterSource.DEFAULT:
        port = _find_free_block(start_port, instances, used_ports)
        if port is None:
            raise click.ClickException(
                f'No free block of {instances} port(s) at or above {start_port}.'
            )
    else:
        port = start_port
        clashing = sorted(used_ports & {port + i for i in range(instances)})
        if clashing:
            raise click.ClickException(
                f'Port(s) already in use by running instances: {clashing}'
            )

    STATE_DIR.mkdir(parents=True, exist_ok=True)
    entries = list(running)
    start_index = len(entries)
    for i in range(instances):
        instance_port = port + i
        env = os.environ.copy()
        env['INSTANCE'] = str(start_index + i)
        env['FIRMWARE_VERSION'] = firmware_version
        env['UPGRADE_FIRMWARE_VERSION'] = upgrade_version
        env['TEMPLATE'] = template
        if latency is not None:
            env['LATENCY_MS'] = str(latency)
        log_path = STATE_DIR / f'instance-{instance_port}.log'
        with log_path.open('w') as log:
            proc = subprocess.Popen(
                [
                    sys.executable,
                    '-m',
                    'flask',
                    '--app',
                    'tasmota_faker.server',
                    'run',
                    '--host',
                    '0.0.0.0',
                    '--port',
                    str(instance_port),
                ],
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
        entries.append(
            {
                'pid': proc.pid,
                'port': instance_port,
                'instance': start_index + i,
                'log': str(log_path),
            }
        )
        click.echo(
            f'Started instance {start_index + i} on port {instance_port} (PID {proc.pid})'
        )
        time.sleep(0.1)

    write_instances(entries)
    click.echo(f'{len(entries)} instance(s) now running. Tracked in {PID_FILE}')


@cli.command()
def stop() -> None:
    """Stop all tracked instances."""
    instances = read_instances()
    if not instances:
        click.echo('No instances tracked.')
        return

    for entry in instances:
        pid = entry['pid']
        if not is_running(pid):
            click.echo(f'PID {pid} (port {entry["port"]}) not running, stale entry.')
            continue
        os.kill(pid, signal.SIGTERM)
        for _ in range(20):
            if not is_running(pid):
                break
            time.sleep(0.1)
        if is_running(pid):
            os.kill(pid, signal.SIGKILL)
        click.echo(f'Stopped PID {pid} (port {entry["port"]}).')

    PID_FILE.unlink(missing_ok=True)


@cli.command()
def status() -> None:
    """Show tracked instances."""
    instances = read_instances()
    if not instances:
        click.echo('No instances tracked.')
        return

    for entry in instances:
        state = 'running' if is_running(entry['pid']) else 'dead'
        click.echo(
            f'instance {entry["instance"]}  PID {entry["pid"]}  '
            f'port {entry["port"]}  {state}  log: {entry["log"]}'
        )

    running_count = sum(1 for e in instances if is_running(e['pid']))
    click.echo(f'{running_count} instance(s) running.')


@dataclass
class TasmoAdminDevice:
    id: int
    name: str
    ip: str
    username: str
    password: str
    img: str
    position: int
    device_all_off: int
    device_protect_on: int
    device_protect_off: int
    is_updatable: int
    port: int
    friendly_name: str
    device_confirm_toggle: int
    mqtt_topic: str
    device_hide_from_startpage: int

    def to_csv_row(self) -> list:
        return [getattr(self, f.name) for f in fields(self)]

    @classmethod
    def from_instance(cls, idx: int, entry: dict, host_ip: str) -> 'TasmoAdminDevice':
        port = entry['port']
        name = f'test-device-{entry["instance"]}'
        return cls(
            id=idx,
            name=name,
            ip=host_ip,
            username='',
            password='',
            img='bulb_1',
            position=idx,
            device_all_off=1,
            device_protect_on=0,
            device_protect_off=0,
            is_updatable=1,
            port=port,
            friendly_name=name,
            device_confirm_toggle=0,
            mqtt_topic='',
            device_hide_from_startpage=0,
        )


@cli.command(name='dump-csv')
@click.argument(
    'directory',
    type=click.Path(file_okay=False, dir_okay=True, path_type=Path),
    default=Path.cwd(),
    required=False,
)
def dump_csv(directory: Path) -> None:
    """Write a TasmoAdmin devices.csv for all running instances into DIRECTORY."""
    instances = [e for e in read_instances() if is_running(e['pid'])]
    if not instances:
        raise click.ClickException('No running instances tracked.')

    host_ip = _host_ip()
    devices = [
        TasmoAdminDevice.from_instance(idx, entry, host_ip)
        for idx, entry in enumerate(
            sorted(instances, key=lambda e: e['instance']), start=1
        )
    ]

    directory.mkdir(parents=True, exist_ok=True)
    out_path = directory / 'devices.csv'
    with out_path.open('w', newline='') as fh:
        writer = csv.writer(fh)
        for device in devices:
            writer.writerow(device.to_csv_row())

    click.echo(f'Wrote {len(devices)} device(s) to {out_path}')


def _host_ip() -> str:
    """Primary outbound IPv4 address; '127.0.0.1' if undeterminable."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(('192.0.2.1', 80))  # TEST-NET-1; UDP connect sends nothing
        return s.getsockname()[0]
    except OSError:
        return '127.0.0.1'
    finally:
        s.close()


@cli.command()
@click.option(
    '--port',
    type=int,
    default=DEFAULT_PORT,
    show_default=True,
    help='Port to listen on.',
)
def run(port: int) -> None:
    """Run a single instance in the foreground."""
    from tasmota_faker.server import app

    app.run(host='0.0.0.0', port=port)


if __name__ == '__main__':
    cli()
