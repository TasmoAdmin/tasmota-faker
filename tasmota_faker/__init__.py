import importlib.resources
import os
import random
from datetime import UTC, datetime, timedelta
from typing import Any

import jinja2

device_name = 'test-device'

DEFAULT_OTA_URL = os.getenv(
    'OTA_URL', 'http://example.com/data/firmwares/tasmota.bin.gz'
)

device_state: dict[str, Any] = {
    'firmware_version': os.getenv('FIRMWARE_VERSION', '15.0.0') + '(tasmota)',
    'upgrade_version': os.getenv('UPGRADE_FIRMWARE_VERSION', '15.2.0') + '(tasmota)',
    'ota_url': DEFAULT_OTA_URL,
    'power': {1: True},
}


def random_mac() -> str:
    octets = [
        0x02,
        random.randint(0, 0xFF),
        random.randint(0, 0xFF),
        random.randint(0, 0xFF),
        random.randint(0, 0xFF),
        random.randint(0, 0xFF),
    ]
    return ':'.join(f'{o:02X}' for o in octets)


mac_address = random_mac()
bssid = random_mac()


startup_utc = datetime.now() - timedelta(hours=1)
startup_utc_str = startup_utc.strftime('%Y-%m-%dT%H:%M:%S')
bc_reset_time_str = (startup_utc - timedelta(days=1)).strftime('%Y-%m-%dT%H:%M:%S')


def last_sunday(year: int, month: int) -> datetime:
    if month == 12:
        day = datetime(year, 12, 31)
    else:
        day = datetime(year, month + 1, 1) - timedelta(days=1)
    while day.weekday() != 6:
        day -= timedelta(days=1)
    return day


def dst_transitions() -> tuple:
    year = datetime.now().year
    start = last_sunday(year, 3).replace(hour=2)
    end = last_sunday(year, 10).replace(hour=3)
    fmt = '%Y-%m-%dT%H:%M:%S'
    return start.strftime(fmt), end.strftime(fmt)


start_dst, end_dst = dst_transitions()
sunrise = f'{random.randint(4, 6):02d}:{random.randint(0, 59):02d}'
sunset = f'{random.randint(19, 22):02d}:{random.randint(0, 59):02d}'


def timezone_offset() -> str:
    # Matches the eu-central DST rules encoded in dst_transitions():
    # +02:00 while DST is active, +01:00 otherwise.
    now = datetime.now()
    start = last_sunday(now.year, 3).replace(hour=2)
    end = last_sunday(now.year, 10).replace(hour=3)
    return '+02:00' if start <= now < end else '+01:00'


def uptime() -> str:
    delta = datetime.now() - startup_utc
    total_seconds = int(delta.total_seconds())
    days, remainder = divmod(total_seconds, 86400)
    hours, remainder = divmod(remainder, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f'{days}T{hours:02d}:{minutes:02d}:{seconds:02d}'


def uptime_sec() -> int:
    return int((datetime.now() - startup_utc).total_seconds())


class NoTemplateException(Exception):
    pass


def rssi_value() -> int:
    return random.randint(1, 100)


def _load_template(name: str) -> str:
    template = importlib.resources.files('tasmota_faker').joinpath(
        f'templates/{name}.json.jinja'
    )

    if not template.is_file():
        raise NoTemplateException(f"Template with the name '{name}' not found!")

    return template.read_text()


def status_template(name: str, host_name: str, instance: str) -> str:
    template_content = _load_template(name)
    environment = jinja2.Environment()
    template = environment.from_string(template_content)
    power_bitmask = sum(1 << (i - 1) for i, on in device_state['power'].items() if on)
    return template.render(
        device_name=f'{device_name}-{instance}',
        firmware_version=device_state['firmware_version'],
        ota_url=device_state['ota_url'],
        ip_address=host_name,
        rssi_value=rssi_value(),
        mac_address=mac_address,
        bssid=bssid,
        startup_utc=startup_utc_str,
        bc_reset_time=bc_reset_time_str,
        utc_time=datetime.now(UTC).strftime('%Y-%m-%dT%H:%M:%S'),
        local_time=datetime.now().strftime('%Y-%m-%dT%H:%M:%S'),
        start_dst=start_dst,
        end_dst=end_dst,
        sunrise=sunrise,
        sunset=sunset,
        uptime=uptime(),
        uptime_sec=uptime_sec(),
        power1_state='ON' if device_state['power'].get(1, False) else 'OFF',
        power_bitmask=power_bitmask,
        timezone=timezone_offset(),
    )
