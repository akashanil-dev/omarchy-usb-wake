import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import usb_wake as wake


class TestWake(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        paths = patch.multiple(wake, **{k: base/k for k in ('RULES','LOCK','STATE','USB','LIDS')})
        paths.start()
        self.addCleanup(paths.stop)
        self.switch = wake.LIDS/'LID1/state'
        self.switch.parent.mkdir(parents=True)
        self.switch.write_text('state: open')
        self.a = self.device('1-1', 'enabled')
        self.b = self.device('1-2', 'disabled')
        self.key = '1234:abcd@p1-1'

    def device(self, port, value, serial=''):
        p = wake.USB/port
        (p/'power').mkdir(parents=True)
        for name, text in [('power/wakeup',value),('idVendor','1234'),('idProduct','abcd'),
                           ('product','<img src="bad">'),('devnum','6'),('serial',serial)]:
            (p/name).write_text(text)
        return p/'power/wakeup'

    def close(self):
        self.switch.write_text('state: closed')
        wake.apply('lid')

    def test_restore_both_after_duplicate_hooks(self):
        wake.apply('set', {self.key:'block','1234:abcd@p1-2':'allow'})
        self.assertEqual(self.a.read_text(), 'enabled')
        self.close()
        for reason in ('pre','post','hotplug'):
            wake.apply(reason)
            self.assertEqual(self.a.read_text().strip(), 'disabled')
            self.assertEqual(self.b.read_text().strip(), 'enabled')
        self.switch.write_text('state: open')
        wake.apply('lid')
        self.assertEqual(self.a.read_text().strip(), 'enabled')
        self.assertEqual(self.b.read_text().strip(), 'disabled')
        self.assertFalse(wake.load(wake.STATE))

    def test_system_reset_and_shutdown(self):
        self.close()
        wake.apply('set', {self.key:'block'})
        wake.apply('set', {self.key:'system'})
        self.assertEqual(self.a.read_text().strip(), 'enabled')
        wake.apply('set', {self.key:'block'})
        wake.apply('restore')
        self.assertEqual(self.a.read_text().strip(), 'enabled')

    def test_port_isolation_and_new_instance(self):
        self.b.write_text('enabled')
        wake.apply('set',{self.key:'block'})
        self.close()
        self.assertEqual(self.b.read_text(), 'enabled')
        (self.a.parents[1]/'devnum').write_text('7')
        wake.apply('hotplug')
        wake.apply('restore')
        self.assertEqual(self.a.read_text().strip(), 'disabled')

    def test_offline_removal(self):
        wake.apply('set',{self.key:'block'})
        self.a.unlink()
        wake.apply('set',{self.key:'system'})
        self.assertEqual(wake.load(wake.RULES), {})

    def test_untrusted_fields_and_serial(self):
        self.device('1-3','enabled','unique')
        d = list(wake.devices())[-1][1]
        self.assertNotIn('unique',d['key'])
        self.assertRegex(d['key'],wake.KEY)
        self.assertEqual(d['name'],'<img src="bad">')
        qml = Path(__file__).with_name('UsbWake.qml').read_text()
        self.assertIn('textFormat: Text.PlainText',qml)
        self.assertNotIn('tooltipText: modelData', qml)

    def test_exclusions(self):
        (self.a.parents[1]/'bDeviceClass').write_text('09')
        self.b.write_text('')
        self.device('1-4:1.0','disabled')
        self.assertFalse(list(wake.devices()))

    def test_invalid_input_leaves_rules_untouched(self):
        for change in [{self.key:'block','../../out':'allow'}, {self.key:'bad'},
                       {'0000:0000@p1-2':'allow'}, [], {}, {'a'*400:'system'}]:
            with self.assertRaises(ValueError):
                wake.apply('set',change)
            self.assertFalse(wake.RULES.exists())

    def test_missing_lid(self):
        self.switch.unlink()
        with self.assertRaises(RuntimeError):
            wake.apply('set',{self.key:'block'})
