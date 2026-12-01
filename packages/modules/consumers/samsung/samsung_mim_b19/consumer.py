"""Samsung MIM-B19N/B19NT, DB68-07538A-03, pages 8-16.

Addresses are zero-based PDU addresses. Read-only points use FC04,
read/write points FC03. No bulk reads across unsupported register gaps.
"""
import logging
import threading
import time

from modules.common.abstract_device import DeviceDescriptor
from modules.common.component_state import ConsumerState
from modules.common.configurable_consumer import ConfigurableConsumer
from modules.common.modbus import ModbusDataType, ModbusTcpClient_
from modules.consumers.samsung.samsung_mim_b19.config import SamsungMimB19

log = logging.getLogger(__name__)


class SamsungInterface:
    def __init__(self, config):
        if type(config.indoor_unit) is not int or not 0 <= config.indoor_unit <= 47:
            raise ValueError("Samsung: Innengeräteadresse muss zwischen 0 und 47 liegen.")
        if type(config.modbus_id) is not int or not 1 <= config.modbus_id <= 247:
            raise ValueError("Samsung: Modbus-ID muss zwischen 1 und 247 liegen.")
        if config.control not in ("heating", "hot_water"):
            raise ValueError("Samsung: Steuerung muss heating oder hot_water sein.")
        self.client = ModbusTcpClient_(config.ip_address, config.port)
        self.unit = config.modbus_id
        self.base = 50 + config.indoor_unit * 50
        self.control_offset = 2 if config.control == "heating" else 22
        self.lock = threading.RLock()

    def _request(self, method, *args, **kwargs):
        # Manual p.10: >=10 ms after each response, including failed requests.
        with self.lock:
            try:
                return method(*args, unit=self.unit, **kwargs)
            finally:
                time.sleep(0.01)

    def _input(self, address, signed=False):
        return self._request(self.client.read_input_registers, address,
                             ModbusDataType.INT_16 if signed else ModbusDataType.UINT_16)

    def _holding(self, offset):
        return self._request(self.client.read_holding_registers, self.base + offset, ModbusDataType.UINT_16)

    def _check_ready(self):
        interface_error = self._input(0)
        if interface_error:
            raise ValueError(f"Samsung: Modbus-Modul meldet Fehlerstatus 0x{interface_error:04x}.")
        status = self._input(self.base)
        if status & 7 != 7 or status & 8:
            raise ValueError(f"Samsung: Innengerät nicht bereit oder Kommunikationsfehler (Status 0x{status:04x}).")
        model = self._input(self.base + 1) & 0xff
        if model not in (110, 115, 116, 117, 120):
            raise ValueError(f"Samsung: Gerätetyp {model} ist keine unterstützte HE/HT/EHS-Wärmepumpe.")
        for address, name in ((1, "Außengerät"), (self.base + 13, "Innengerät")):
            error = self._input(address)
            if error:
                raise ValueError(f"Samsung: {name} meldet Fehlercode {error}.")

    def update(self):
        with self.lock:
            self._check_ready()
            state = self._holding(self.control_offset)
            if state not in (0, 1):
                raise ValueError(f"Samsung: Ungültiger Ein/Aus-Status {state}.")
            # Return, supply and DHW tank, signed 16 bit, 0.1 °C.
            temperatures = [self._input(self.base + offset, signed=True) / 10 for offset in (15, 16, 25)]
            # No electrical power/energy registers in this manual. Use an extra meter.
            return ConsumerState(state=bool(state), temperatures=temperatures)

    def switch(self, enabled):
        with self.lock:
            self._check_ready()
            target = int(enabled)
            current = self._holding(self.control_offset)
            if current not in (0, 1):
                raise ValueError(f"Samsung: Ungültiger Ein/Aus-Status {current}.")
            if current == target:
                return
            # FC06; unlike the common write wrapper, check the actual Modbus
            # response so a rejected command cannot silently appear successful.
            self.client.connect()
            response = self._request(self.client._delegate.write_register,
                                     self.base + self.control_offset, target)
            if response.isError():
                raise IOError(f"Samsung: Schreibbefehl abgelehnt: {response}")
            # The indoor unit reports status asynchronously (manual p.9).
            # Read back once, never repeatedly write while waiting for it.
            actual = self._holding(self.control_offset)
            if actual != target:
                log.debug("Samsung: Schaltbefehl bestätigt; Statusübernahme steht noch aus (%s).", actual)


def create_consumer(config: SamsungMimB19):
    interface = None

    def initializer():
        nonlocal interface
        if interface is not None:
            interface.client.close()
        interface = SamsungInterface(config.configuration)

    return ConfigurableConsumer(consumer_config=config,
                                initializer=initializer,
                                error_handler=initializer,
                                update=lambda: interface.update(),
                                switch_on=lambda: interface.switch(True),
                                switch_off=lambda: interface.switch(False))


device_descriptor = DeviceDescriptor(configuration_factory=SamsungMimB19)
