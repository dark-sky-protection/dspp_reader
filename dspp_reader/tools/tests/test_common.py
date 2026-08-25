import argparse
import os
import sys
import logging
from unittest import TestCase
from unittest.mock import patch, MagicMock, mock_open, call

import pytest
import yaml

from  dspp_reader.tools.common import read_device
from dspp_reader.sqmle.scripts import CONFIG_FIELDS_DEFAULT as CONFIG_FIELDS_DEFAULT_SQMLE


class ReadDeviceTestCase(TestCase):
    """Tests for read_device()."""

    def setUp(self):
        self.device_type = 'sqm-le'
        self.config_fields_default = CONFIG_FIELDS_DEFAULT_SQMLE
        self.args = []
        self.config_file = 'test_config.yaml'
        with open(self.config_file, 'w') as f:
            yaml.dump(self.config_fields_default, f, sort_keys=False, default_flow_style=False)

    def tearDown(self):
        if os.path.exists(self.config_file):
            os.unlink(self.config_file)

    @patch('dspp_reader.tools.common.get_args')
    def test_config_file_example(self, mock_get_args):
        mock_get_args.return_value = argparse.Namespace(config_file_example=True)

        self.assertRaises(SystemExit, read_device, device_type=self.device_type, config_fields_default=self.config_fields_default)

    @patch('dspp_reader.tools.common.yaml.safe_load')
    @patch('dspp_reader.tools.common.get_args')
    def test_config_file(self, mock_get_args, mock_safe_load):
        mock_get_args.return_value = argparse.Namespace(config_file_example=False,
                                                        config_file=self.config_file,
                                                        save_logs_to='.',
                                                        api_token='',
                                                        debug=False)
        mock_safe_load.side_effect = RuntimeError("Stop execution")

        with self.assertRaises(RuntimeError):
            read_device(device_type=self.device_type, config_fields_default=self.config_fields_default)

        mock_safe_load.assert_called_once()

    @patch('dspp_reader.tools.common.get_args')
    def test_invalid_fields(self, mock_get_args):
        mock_get_args.return_value = argparse.Namespace(config_file_example=False,
                                                        config_file=self.config_file,
                                                        debug=False)

        with self.assertRaises(SystemExit):
            read_device(device_type=self.device_type, config_fields_default=self.config_fields_default)
