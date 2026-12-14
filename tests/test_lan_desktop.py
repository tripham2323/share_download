import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication

from desktop.window import MainWindow
from file_store import FileStore
from server import FileServer


class LanConnectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_settings_counts_a_live_empty_server_and_clears_changed_address(self):
        with TemporaryDirectory() as directory:
            listener = FileServer(FileStore(Path(directory)), '127.0.0.1', 0)
            listener.start()
            self.addCleanup(listener.shutdown)
            window = MainWindow()
            self.addCleanup(window.close)
            form = window.config_form
            form.add_server('S1', *listener.address)
            form.add_server('S2', '', 5002)
            window.show()
            window.nav_buttons[2].click()
            deadline = time.monotonic() + 3
            while '1/2' not in form.connection_summary.text() and time.monotonic() < deadline:
                self.app.processEvents()
                time.sleep(.01)
            self.assertIn('1/2', form.connection_summary.text())
            self.assertIn('Trực tuyến', form.rows[0].status.text())
            self.assertIn('Chưa nhập địa chỉ', form.rows[1].status.text())
            listener.shutdown()
            form.check_status_button.click()
            deadline = time.monotonic() + 3
            while '0/2' not in form.connection_summary.text() and time.monotonic() < deadline:
                self.app.processEvents()
                time.sleep(.01)
            self.assertIn('0/2', form.connection_summary.text())
            self.assertIn('Không phản hồi', form.rows[0].status.text())
            form.rows[0].host.clear()
            self.assertIn('Chưa nhập địa chỉ', form.rows[0].status.text())
            self.assertNotIn('0/2', form.connection_summary.text())

    def test_manual_connection_probes_before_replacing_existing_sources(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            listener = FileServer(FileStore(root / 'files'), '127.0.0.1', 0)
            listener.start()
            self.addCleanup(listener.shutdown)
            window = MainWindow()
            self.addCleanup(window.close)
            window.config_form.add_server('Previous', '127.0.0.1', 1)
            with patch('desktop.window.APP_DIR', root):
                window.catalog.connect_button.click()
                dialog = window._lan_dialog
                dialog.address.setText(f'127.0.0.1:{listener.address[1]}')
                dialog.check_button.click()
                deadline = time.monotonic() + 3
                while not dialog.apply_button.isEnabled() and time.monotonic() < deadline:
                    self.app.processEvents()
                    time.sleep(.01)
                self.assertTrue(dialog.apply_button.isEnabled(), dialog.status.text())
                self.assertEqual('Previous', window.config_form.catalog_sources()[0].name)
                self.assertFalse((root / 'client_config.json').exists())
                dialog.apply_button.click()
                self.assertEqual(listener.address[1], window.config_form.catalog_sources()[0].port)
                self.assertTrue((root / 'client_config.json').is_file())
