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
