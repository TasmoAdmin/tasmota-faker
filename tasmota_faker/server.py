import json
import os
import random
import re
import time

from flask import Flask, Response, request

from tasmota_faker import DEFAULT_OTA_URL, device_state, status_template

instance = os.getenv('INSTANCE', '1')

app = Flask(__name__)

latency_ms = int(os.getenv('LATENCY_MS', '0'))


@app.before_request
def add_latency() -> None:
    if latency_ms:
        time.sleep(random.uniform(0, latency_ms / 1000))


@app.route('/')
def index():
    return 'Welcome to Tasmota Faker!'


@app.route('/cm')
def cm():
    args = request.args

    cmnd = args.get('cmnd')

    if not cmnd:
        return Response('No command provided!', status=400)

    cmnd = cmnd.lower()

    if cmnd == 'status 0':
        return status_template(
            os.getenv('TEMPLATE', 'esp8285'), request.host.split(':')[0], instance
        )

    if cmnd.startswith('otaurl'):
        url = request.args.get('cmnd')[len('OtaUrl') :].strip()
        if url == '1':
            device_state['ota_url'] = DEFAULT_OTA_URL
        elif url:
            device_state['ota_url'] = url
        return Response(
            json.dumps({'OtaUrl': device_state['ota_url']}),
            content_type='application/json',
        )

    power_match = re.match(r'power(\d+)(?:\s+(\S+))?$', cmnd)
    if power_match:
        index = int(power_match.group(1))
        action = (power_match.group(2) or '').strip()
        current = device_state['power'].get(index, False)
        if action in ('toggle', '2'):
            new_state = not current
        elif action in ('on', '1'):
            new_state = True
        elif action in ('off', '0'):
            new_state = False
        elif action == '':
            new_state = current
        else:
            return Response(f"Command '{cmnd}' received!", status=501)
        device_state['power'][index] = new_state
        return Response(
            json.dumps({f'POWER{index}': 'ON' if new_state else 'OFF'}),
            content_type='application/json',
        )

    if cmnd == 'upgrade 1' or cmnd == 'upgrade':
        ota_url = device_state['ota_url']
        filename = ota_url.rsplit('/', 1)[-1]
        version_match = re.search(r'(\d+(?:\.\d+)+)', filename)
        device_state['firmware_version'] = (
            version_match.group(1) + '(tasmota)'
            if version_match
            else device_state['upgrade_version']
        )
        return Response(
            json.dumps(
                {
                    'Upgrade': 'Version '
                    + device_state['firmware_version']
                    + ' from '
                    + ota_url
                }
            ),
            content_type='application/json',
        )

    return Response(f"Command '{cmnd}' received!", status=501)
