#!/usr/bin/python -I
"""USB Wake. Read-only discovery runs as the desktop user. Writes run as root."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import select
import socket
import subprocess
import sys
import tempfile

USB = Path('/sys/bus/usb/devices')
LIDS = Path('/proc/acpi/button/lid')
INPUT = Path('/sys/class/input')
RULES = Path('/etc/omarchy-usb-wake.json')
STATE = Path('/run/omarchy-usb-wake.json')
LOCK = Path('/run/omarchy-usb-wake.lock')
HOOK = Path('/usr/lib/systemd/system-sleep/omarchy-usb-wake')
UNIT = 'omarchy-usb-wake.service'
KEY = re.compile(r'[0-9a-f]{4}:[0-9a-f]{4}@(s[0-9a-f]{16}|p[0-9.-]{3,40})')
MODES = {'allow': 'enabled', 'block': 'disabled'}


def load(path):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return {}


def save(path, data, mode=0o600):
    with tempfile.NamedTemporaryFile('w', dir=path.parent, delete=False) as f:
        try:
            json.dump(data, f, sort_keys=True, indent=2)
            f.write('\n')
            f.flush()
            os.fchmod(f.fileno(), mode)
            os.fsync(f.fileno())
            os.replace(f.name, path)
        finally:
            Path(f.name).unlink(missing_ok=True)


def lid():
    states = [p.read_text().split()[-1] for p in LIDS.glob('*/state')]
    if 'closed' in states:
        return 'closed'
    return 'open' if 'open' in states else 'unknown'


def field(path):
    try:
        return ' '.join(path.read_text(errors='replace').split())[:96]
    except OSError:
        return ''


def devices():
    for dev in sorted(USB.glob('*-*')):
        if not re.fullmatch(r'\d+-\d+(?:\.\d+)*', dev.name):
            continue
        if field(dev/'bDeviceClass') == '09':
            continue
        wake = field(dev/'power/wakeup')
        if wake not in MODES.values():
            continue
        model = field(dev/'idVendor') + ':' + field(dev/'idProduct')
        serial = field(dev/'serial')
        identity = 's' + hashlib.sha256(serial.encode()).hexdigest()[:16] if serial else 'p' + dev.name
        key = model + '@' + identity
        if not KEY.fullmatch(key):
            continue
        vendor, product = field(dev/'manufacturer'), field(dev/'product')
        name = product if product.lower().startswith(vendor.lower()) else (vendor + ' ' + product).strip()
        if not name and field(dev/'bDeviceClass') == 'e0':
            name = 'Bluetooth / wireless'
        yield dev, dict(key=key, name=name or model, port=dev.name, wake=wake,
                        instance=dev.name + '/' + field(dev/'devnum'))


def status():
    rules = load(RULES)
    rows = []
    for _, d in devices():
        d['mode'] = rules.get(d['key'], 'system')
        rows.append(d)
    for key in sorted(rules.keys() - {d['key'] for d in rows}):
        rows.append(dict(key=key, name=key[:9], port='', wake='', mode=rules[key]))
    installed = HOOK.is_file()
    active = installed and subprocess.run(
        ['/usr/bin/systemctl', 'is-active', '--quiet', UNIT], timeout=5).returncode == 0
    print(json.dumps(dict(devices=rows, lid=lid(), installed=installed, active=active)))


def reconcile(reason, rules, restore=False):
    # Snapshot before changing sysfs. Repeated pre-sleep events must never
    # overwrite the original value with the closed-lid policy.
    state = load(STATE)
    before = state.copy()
    closed = not restore and lid() == 'closed'
    present = set()
    errors = []
    for dev, d in devices():
        key = d['key']
        token = key + '/' + d['instance']
        present.add(token)
        target = MODES.get(rules.get(key)) if closed else None
        if target is not None and token not in state:
            state[token] = d['wake']
            save(STATE, state)
        if token not in state:
            continue
        desired = target or state[token]
        path = dev/'power/wakeup'
        try:
            if d['wake'] != desired:
                path.write_text(desired + '\n')
            if path.read_text().strip() != desired:
                raise OSError('Wake setting did not stick')
            if target is None:
                del state[token]
            print(f"{reason} {dev.name} {d['wake']} -> {desired}", flush=True)
        except FileNotFoundError:
            continue
        except OSError as error:
            errors.append(f'{dev.name}: {error}')
    state = {k: v for k, v in state.items() if k in present}
    if state != before or state != load(STATE):
        save(STATE, state)
    if errors:
        raise RuntimeError('; '.join(errors))


def apply(reason, changes=None):
    with LOCK.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        rules = load(RULES)
        if changes is not None:
            if not isinstance(changes, dict) or not 1 <= len(changes) <= 256:
                raise ValueError('Invalid changes')
            connected = {d['key'] for _, d in devices()}
            for key, mode in changes.items():
                if not KEY.fullmatch(key):
                    raise ValueError('Invalid USB identity')
                if mode == 'system':
                    rules.pop(key, None)
                elif mode in MODES and key in connected:
                    rules[key] = mode
                else:
                    raise ValueError('Invalid mode or disconnected device')
            if lid() == 'unknown':
                raise RuntimeError('No ACPI lid')
            save(RULES, rules, 0o644)
        reconcile(reason, rules, restore=reason == 'restore')


def watch():
    inputs = [os.open('/dev/input/' + p.name, os.O_RDONLY)
              for p in INPUT.glob('event*') if field(p/'device/name') == 'Lid Switch']
    if not inputs or lid() == 'unknown':
        raise RuntimeError('No supported ACPI lid switch')
    sock = socket.socket(socket.AF_NETLINK, socket.SOCK_DGRAM, 15)
    sock.bind((0, 1))
    apply('start')
    while True:
        ready, _, _ = select.select(inputs + [sock], [], [])
        for item in ready:
            if item is sock:
                msg, addr = sock.recvfrom(16384)
                if (addr[0] == 0 and b'SUBSYSTEM=usb\0' in msg and b'DEVTYPE=usb_device\0' in msg
                        and msg.startswith((b'add@', b'bind@', b'remove@'))):
                    apply('hotplug')
            else:
                if not os.read(item, 4096):
                    raise RuntimeError('Lid switch disconnected')
                apply('lid')


def main(args):
    if args == ['status']:
        return status()
    if os.geteuid() != 0:
        raise PermissionError('Administrator authentication required')
    if args == ['watch']:
        return watch()
    if len(args) == 2 and args[0] == 'set' and len(args[1]) <= 32000:
        return apply('set', json.loads(args[1]))
    if len(args) == 2 and args[0] in ('pre', 'post'):
        if subprocess.run(['/usr/bin/systemctl', 'is-active', '--quiet', UNIT], timeout=5).returncode == 0:
            apply(args[0])
        return
    if args == ['restore']:
        return apply('restore')
    raise SystemExit('Expected status, set, watch, restore, pre or post')


if __name__ == '__main__':
    main(sys.argv[1:])
