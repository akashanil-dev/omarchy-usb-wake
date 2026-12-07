# USB Wake

Choose which USB devices can wake your Omarchy laptop while the lid is closed. For example, block a wireless mouse receiver in your bag and let a keyboard wake your docked laptop. When you open the lid, USB Wake restores each device’s previous wake setting.

![USB Wake panel with example devices and closed-lid rules](preview.png)

## Installation

Requires Omarchy 4.6 with Quickshell, Python 3, systemd, polkit with a desktop authentication agent, and a laptop with a Linux ACPI lid switch. The setup script uses Bash, coreutils and grep. No pip packages or network services are needed.

```sh
omarchy plugin add https://github.com/akashanil-dev/omarchy-usb-wake.git --enable
cd ~/.config/omarchy/plugins/io.github.akashanil-dev.usb-wake
# Review setup, usb_wake.py and omarchy-usb-wake.service before installing.
sudo ./setup install
```

The widget can list devices before setup. Changing a kernel wake setting requires the system helper. If the USB icon is missing, run `omarchy bar put io.github.akashanil-dev.usb-wake --section right`.

## Usage

Click the USB icon, choose a setting for each device, then click **Apply** and authenticate. **Refresh** rescans connected devices. **Discard** clears pending changes.

| Setting | While the lid is closed |
| --- | --- |
| System | Leave the device alone. Also removes an existing rule. |
| Block | Disable USB remote wake for this device. |
| Allow | Enable USB remote wake if the hardware supports it. |

Rules apply system-wide and persist across reboots. Open-lid wake settings stay under normal system control. Sleep and lid-close actions remain up to your existing power manager. Only devices with a writable-by-root Linux wake setting are listed. Hubs and host controllers are excluded.

A receiver shared by a keyboard and mouse counts as one device. USB Wake matches the vendor and product IDs plus a hash of the serial when available. Devices without a serial use the USB port instead. Moving one to a new port requires a new rule. Devices reporting an identical serial and model share a rule. A disconnected rule can be cleared with **System**.

The helper watches lid and USB events and checks again around system sleep. It only writes the selected devices’ `power/wakeup` attributes. Firmware, controller settings and other wake sources can still affect resume. Keep a working way to wake the laptop when testing.

## Permissions and updates

The widget runs as your user. Apply sends only device keys and choices to a fixed root-owned helper through pkexec. No passwordless sudo rules are added. The helper uses the lid input event device, USB kernel events and local sysfs files. Device rules (IDs, port or serial hash, and action) are readable locally in `/etc/omarchy-usb-wake.json`. Original settings live under `/run` until restored. No telemetry.

The helper is installed at `/usr/lib/systemd/system-sleep/omarchy-usb-wake` and the service at `/etc/systemd/system/omarchy-usb-wake.service`. Updating the widget alone leaves the installed helper unchanged. Review changes and rerun `sudo ./setup install` from the plugin directory after a helper update. Avoid other rules that write the same wake settings.

## Troubleshooting

```sh
systemctl status omarchy-usb-wake.service
journalctl -b -u omarchy-usb-wake.service
python -I usb_wake.py status
```

Run `python -m unittest -v` in the repository to test the policy on simulated devices without root privileges.

## Removal

Remove the helper before deleting the widget. This restores managed settings for connected devices and deletes the saved rules. Disabling the widget alone leaves the system service running.

```sh
cd ~/.config/omarchy/plugins/io.github.akashanil-dev.usb-wake
sudo ./setup remove
cd ~
omarchy plugin remove io.github.akashanil-dev.usb-wake
```

## License

[MIT](LICENSE)
