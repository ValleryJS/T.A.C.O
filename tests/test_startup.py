"""Regression tests for the entry point, including the rotating log handler."""
import logging
import tempfile
import unittest
from logging.handlers import RotatingFileHandler
from pathlib import Path
from unittest.mock import patch

from betty import config
from betty.__main__ import setup_logging


class TestStartup(unittest.TestCase):
    def test_setup_logging_opens_rotating_log_file(self):
        logger = logging.getLogger('betty')
        old_handlers, old_level = logger.handlers[:], logger.level
        logger.handlers = []
        try:
            with tempfile.TemporaryDirectory() as directory:
                try:
                    with patch.object(config, 'APP_DIR', directory):
                        setup_logging()
                    self.assertTrue(any(isinstance(h, RotatingFileHandler) for h in logger.handlers))
                    logger.info('startup logging verified')
                    log_file = Path(directory) / 'logs' / 'sentinel.log'
                    self.assertIn('startup logging verified', log_file.read_text(encoding='utf-8'))
                finally:
                    for handler in logger.handlers:
                        handler.close()
        finally:
            logger.handlers = old_handlers
            logger.setLevel(old_level)


if __name__ == '__main__':
    unittest.main()
