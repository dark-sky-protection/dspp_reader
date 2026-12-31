import datetime
import json
import os
import socket
import logging
import sys
from json import JSONDecodeError
from time import sleep

from pathlib import Path
from requests.exceptions import ConnectionError
from zoneinfo import ZoneInfo

import astropy.units as u
import requests
from astropy.units import Quantity

from dspp_reader.tools import Site, Device
from dspp_reader.tools.generics import augment_data, get_filename, clean_data, SKY_BRIGHTNESS_UNIT

logger = logging.getLogger(__name__)


CHANNEL_UNITS = {
    'freq': u.Hz,
    'mag': SKY_BRIGHTNESS_UNIT,
    'zp': u.mag,
}

COLUMN_UNITS = {
    'tamb': u.C,
    'tsky': u.C,
}


class TESSW4C(object):
    """Class that implements the necessary code to read data from TESS-W4 devices."""
    def __init__(self,
                 site_id: str = '',
                 site_name: str = '',
                 site_timezone: str = '',
                 site_latitude: str = '',
                 site_longitude: str = '',
                 site_elevation: str = '',
                 sun_altitude: float = -10,
                 device_type: str = 'tess-w4c',
                 device_id: str = '',
                 device_altitude: float = 0,
                 device_azimuth: float = 0,
                 device_ip: str = '0.0.0.0',
                 device_port: int = 23,
                 delay_between_reads: int = 30,
                 read_always: bool = False,
                 save_to_file: bool = True,
                 save_to_database: bool = False,
                 post_to_api: bool = False,
                 save_files_to: Path = os.getcwd(),
                 api_endpoint: str = '',
                 api_token: str = '',
                 file_format: str = 'tsv'):
        self.site_id = site_id
        self.site_name = site_name
        self.site_timezone = site_timezone
        self.site_latitude = site_latitude
        self.site_longitude = site_longitude
        self.site_elevation = site_elevation
        self.sun_altitude = sun_altitude
        self.device_type = device_type
        self.device_id = device_id
        self.device_altitude = device_altitude
        self.device_azimuth = device_azimuth
        self.device_ip = device_ip
        self.device_port = device_port
        self.delay_between_reads = delay_between_reads
        self.read_always = read_always
        self.save_to_file = save_to_file
        self.save_to_database = save_to_database
        self.post_to_api = post_to_api
        self.save_files_to = Path(save_files_to)
        self.timestamp = datetime.datetime.now(datetime.UTC)
        self.logger_level = logger.getEffectiveLevel()
        self.separator = ' '
        self.file_format = file_format
        self.api_endpoint = api_endpoint
        self.api_token = api_token
        if self.file_format == 'tsv':
            self.separator = '\t'
        elif self.file_format == 'csv':
            self.separator = ','
        elif self.file_format == 'txt':
            self.separator = ' '

        self.site = None
        if all([self.site_id, self.site_name, self.site_timezone, self.site_latitude, self.site_longitude, self.site_elevation]):
            self.site = Site(
                id=self.site_id,
                name=self.site_name,
                latitude=self.site_latitude,
                longitude=self.site_longitude,
                elevation=self.site_elevation,
                timezone=self.site_timezone)
        else:
            logger.error("Not enough site info provided: Please provide: site_id, site_name, site_timezone, site_latitude, site_longitude, site_elevation")

        self.device = None
        if all([self.device_type,
                self.device_id,
                isinstance(float(self.device_altitude), float),
                isinstance(float(self.device_azimuth), float),
                self.device_ip,
                self.device_port]):
            self.device = Device(
                serial_id=self.device_id,
                type=self.device_type,
                altitude=self.device_altitude,
                azimuth=self.device_azimuth,
                site=self.site,
                ip=self.device_ip,
                port=self.device_port)
        else:
            logger.error("Not enough information to define device")

        if not self.device:
            logger.error("Please provide information to define a device.")
            logger.info("Use the argument  --help for more information")
            sys.exit(1)

        if self.save_to_file:
            if not os.path.exists(self.save_files_to):
                try:
                    os.makedirs(self.save_files_to)
                    logger.info(f"Created directory {self.save_files_to}")
                except OSError:
                    logger.error(f"Could not create directory {self.save_files_to}")
                    sys.exit(1)
            logger.info(f"Data will be saved to {self.save_files_to}")

    def __call__(self):
        last_message_id = None
        last_test_of_connection = None
        connection_test_delay = 30  # Minutes
        show_next_sunset_message = True

        try:
            logger.info(f"{self.device_type.upper()} started using TCP/IP")
            if self.site:
                logger.info(f"Using site {self.site.name} at {self.site.latitude} {self.site.longitude}")
            else:
                logger.info("No site was defined or provided")
            if self.device:
                logger.info(f"Using device type {self.device.type} Serial ID {self.device.serial_id} configured with Altitude {self.device.altitude} and Azimuth {self.device.azimuth}")

            while True:
                if self.device and self.device.site:
                    next_period_start, next_period_end, time_to_next_start, time_to_next_end = self.device.site.get_time_range(sun_altitude=self.sun_altitude)
                    if time_to_next_end > time_to_next_start and not self.read_always:
                        if show_next_sunset_message:
                            logger.info(f"Next Sunset (Sun at {self.sun_altitude} degrees from the horizon) is at {next_period_start.to_datetime(timezone=datetime.timezone.utc).strftime('%Y-%m-%d %H:%M:%S %Z')}")
                            show_next_sunset_message = False
                        hours = int(time_to_next_start.sec // 3600)
                        minutes = int((time_to_next_start.sec % 3600) // 60)
                        seconds = int(time_to_next_start.sec % 60)

                        try:
                            if last_test_of_connection is None or datetime.datetime.now(datetime.UTC) - last_test_of_connection > datetime.timedelta(minutes=connection_test_delay):
                                last_test_of_connection = datetime.datetime.now(datetime.UTC)
                                next_test_of_connection = last_test_of_connection + datetime.timedelta(minutes=connection_test_delay)
                                logger.info(f"Testing connection to {self.device.type.upper()} {self.device.serial_id} at {self.device.ip}:{self.device.port}. Next connection test at {next_test_of_connection.strftime('%Y-%m-%d %H:%M:%S %Z')}")
                                with socket.create_connection((self.device.ip, self.device.port)) as sock:
                                    peer = sock.getpeername()
                                    logger.info(f"Successful connection test to {peer[0]}:{peer[1]}.")
                            message = f"Waiting for {hours:02d} hours {minutes:02d} minutes {seconds:02d} seconds until next sunset {next_period_start.to_datetime(timezone=ZoneInfo(self.device.site.timezone)).strftime('%Y-%m-%d %H:%M:%S')} {self.device.site.timezone} "
                            if self.logger_level == logging.DEBUG:
                                logger.debug(message)
                            else:
                                print(f"\r{message}", end="", flush=True)
                            sleep(1)
                        except ConnectionRefusedError as e:
                            error_message = f"Socket error: {e}. The device may be unavailable."
                            logger.error(error_message)
                            sleep(5)
                        except TimeoutError as e:
                            logger.error(f"Socket timed out: {e}")
                            sleep(5)
                        continue
                    else:
                        show_next_sunset_message = True
                else:
                    logger.warning("No device has been defined, this program will continue reading continuously.")

                self.timestamp = datetime.datetime.now(datetime.UTC)

                with socket.create_connection((self.device.ip, self.device.port), timeout=5) as sock:
                    try:
                        data = sock.recv(1024)
                        parsed_data = json.loads(data.decode('utf-8'))
                        message_id = parsed_data['udp']
                        if message_id != last_message_id:
                            last_message_id = message_id

                            augmented_data = augment_data(data=parsed_data,
                                                          timestamp=self.timestamp,
                                                          device=self.device)
                            if self.save_to_file:
                                self._write_to_file(data=augmented_data)
                            if self.save_to_database:
                                self._write_to_database(data=augmented_data)
                            if self.post_to_api:
                                self._post_to_api(data=augmented_data)

                            message = f"Last data point retrieved at {self.timestamp.strftime('%Y-%m-%d %H:%M:%S %Z')} or localtime {self.timestamp.astimezone(ZoneInfo(self.device.site.timezone)).strftime('%Y-%m-%d %H:%M:%S %Z')}"
                            logger.info(message)

                            for i in range(self.delay_between_reads):
                                print(f"\r\rNext read in {self.delay_between_reads - i} seconds...", end="", flush=True)
                                sleep(1)
                            print("")

                        else:
                            logger.debug(f"Message id {message_id} skipped at {self.timestamp.strftime('%Y-%m-%d %H:%M:%S %Z')} because it has the same id as previous message ({last_message_id}).)")
                            continue
                    except TimeoutError:
                        logger.error("Socket timed out")
                        continue
                    except JSONDecodeError as e:
                        logger.error(f"Error parsing data: {e}")
                        if data:
                            logger.error(f"Error parsing string: {data.decode('utf-8')}")
                        continue
                    except ConnectionRefusedError as e:
                        logger.error(f"Socket error: {e}")
                        continue

        except KeyboardInterrupt:
            logger.info(f"{self.device_type.upper()} stopped by user")

    def _get_header(self, data, filename):
        """Create the header of the data file.

        Lists one ``# column: unit`` line for each column with a known unit, followed by the column names.
        """
        columns = []
        units = []
        for key in data.keys():
            if key.startswith('F'):
                for subkey in data[key].keys():
                    column = f"{key}_{subkey}"
                    columns.append(column)
                    if subkey in CHANNEL_UNITS:
                        units.append(f"# {column}: {CHANNEL_UNITS[subkey]}\n")
            else:
                columns.append(key)
                if isinstance(data[key], Quantity):
                    units.append(f"# {key}: {data[key].unit}\n")
                elif key in COLUMN_UNITS:
                    units.append(f"# {key}: {COLUMN_UNITS[key]}\n")
        return f"# File name: {filename}\n{''.join(units)}# {self.separator.join(columns)}\n"

    def _get_line_for_plain_text(self, data):
        fields = []
        for key in data.keys():
            if key.startswith('F'):
                for subkey in data[key].keys():
                    fields.append(str(data[key][subkey]))
            elif isinstance(data[key], Quantity):
                fields.append(str(data[key].value))
            else:
                fields.append(str(data[key]))
        return f"{self.separator.join(fields)}\n"

    def _write_to_file(self, data):
        filename = get_filename(
            save_files_to=self.save_files_to,
            device_name=data['name'],
            device_type=data['type'] if 'type' in data else self.device_type,
            file_format=self.file_format)
        if not os.path.exists(filename):
            header = self._get_header(data=data, filename=filename)
            with open(filename, 'w') as f:
                f.write(header)
        data_line = self._get_line_for_plain_text(data)
        with open(filename, 'a') as f:
            f.write(data_line)
            logger.debug(f"{self.device_type.upper()} data written to {filename}")

    def _write_to_database(self, data):
        print(data)
        raise NotImplementedError

    def _post_to_api(self, data):
        data = clean_data(data)
        organized_data = self._organize_for_api(data=data)

        max_failed_attempts = 5
        failed_attempts = 0
        while failed_attempts < max_failed_attempts:
            try:
                response = requests.post(
                    self.api_endpoint,
                    json=organized_data,
                    headers={
                        'Authorization': f"Token {self.api_token}",
                        'Content-Type': 'application/json'
                    }
                )
                if response.status_code == 201:
                    logger.info(f"Successfully posted data to {self.api_endpoint}")
                    return
                else:
                    logger.error(f"Failed to post data to {self.api_endpoint}")
                    failed_attempts += 1
                    sleep(1)
            except ConnectionError:
                logger.error(f"Failed to connect to {self.api_endpoint}")
                failed_attempts += 1
                sleep(1)

    def _organize_for_api(self, data):
        return {
            "message_id": data['udp'],
            "timestamp": data['timestamp'],
            "localtime": data['localtime'],
            "channel_1": {
                "frequency": data["F1"]['freq'],
                "magnitude": data["F1"]['mag'],
                "zeropoint": data["F1"]['zp']
            }, "channel_2": {
                "frequency": data["F2"]['freq'],
                "magnitude": data["F2"]['mag'],
                "zeropoint": data["F2"]['zp']
            }, "channel_3": {
                "frequency": data["F3"]['freq'],
                "magnitude": data["F3"]['mag'],
                "zeropoint": data["F3"]['zp']
            }, "channel_4": {
                "frequency": data["F4"]['freq'],
                "magnitude": data["F4"]['mag'],
                "zeropoint": data["F4"]['zp']
            },
            "ambient_temperature": data["tamb"],
            "sky_temperature": data["tsky"],
            'device': {
                'type': data['device'],
                'serial_number': data['serial_number'],
                'altitude': data['altitude'],
                'azimuth': data['azimuth'],
                'site': {
                    'id': data['site'],
                    'name': self.device.site.name,
                    'latitude': data['latitude'],
                    'longitude': data['longitude'],
                    'elevation': data['elevation'],
                    'timezone': data['timezone'],
                }
            },
        }
