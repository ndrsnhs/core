from unittest.mock import Mock, call

import pytest

from modules.consumers.samsung.samsung_mim_b19 import consumer
from modules.consumers.samsung.samsung_mim_b19.config import SamsungMimB19, SamsungMimB19Configuration
from modules.common.modbus import ModbusDataType


@pytest.fixture
def device(monkeypatch):
    client = Mock()
    client._delegate.write_register.return_value.isError.return_value = False
    sleep = Mock()
    monkeypatch.setattr(consumer, "ModbusTcpClient_", Mock(return_value=client))
    monkeypatch.setattr(consumer.time, "sleep", sleep)

    def create(indoor_unit=3, control="heating", model=115, status=7, error=0):
        base = 50 + indoor_unit * 50
        values = {0: 0, 1: 0, base: status, base + 1: model, base + 13: error,
                  base + 15: -15, base + 16: 357, base + 25: 482}
        client.read_input_registers.side_effect = lambda address, *_args, **_kwargs: values[address]
        client.read_holding_registers.return_value = 1
        config = SamsungMimB19(configuration=SamsungMimB19Configuration(
            ip_address="192.0.2.1", modbus_id=17, indoor_unit=indoor_unit, control=control))
        return consumer.create_consumer(config)

    return create, client, sleep


@pytest.mark.parametrize("indoor_unit", [0, 3, 47])
@pytest.mark.parametrize("control,offset", [("heating", 2), ("hot_water", 22)])
def test_status_temperature_addressing_and_no_invented_power(device, indoor_unit, control, offset):
    create, client, sleep = device
    module = create(indoor_unit=indoor_unit, control=control)
    result = module.module_updater()
    assert result.power is None
    assert result.imported is None
    assert result.temperatures == [-1.5, 35.7, 48.2]
    assert result.state is True
    base = 50 + indoor_unit * 50
    client.read_holding_registers.assert_called_once_with(base + offset, ModbusDataType.UINT_16, unit=17)
    assert client.read_input_registers.call_args_list[-3:] == [
        call(base + offset, ModbusDataType.INT_16, unit=17) for offset in (15, 16, 25)]
    assert sleep.call_count == client.read_input_registers.call_count + client.read_holding_registers.call_count
    assert all(c == call(0.01) for c in sleep.call_args_list)
    client._delegate.write_register.assert_not_called()


@pytest.mark.parametrize("status", [0, 1, 3, 8, 15])
def test_unready_or_stale_unit_never_read_as_valid_or_switched(device, status):
    create, client, _ = device
    module = create(status=status)
    for action in (module.module_updater, module.module_switch_on, module.module_switch_off):
        with pytest.raises(ValueError, match="nicht bereit"):
            action()
    client.read_holding_registers.assert_not_called()
    client._delegate.write_register.assert_not_called()


@pytest.mark.parametrize("model", [110, 115, 116, 117, 120])
def test_supported_models(device, model):
    create, _, _ = device
    assert create(model=model).module_updater().state is True


def test_reject_non_heat_pump(device):
    create, client, _ = device
    with pytest.raises(ValueError, match="Gerätetyp"):
        create(model=90).module_switch_on()
    client._delegate.write_register.assert_not_called()


@pytest.mark.parametrize("error_address", [0, 1, 213])
def test_module_and_unit_faults_block_writes(device, error_address):
    create, client, _ = device
    module = create()
    original = client.read_input_registers.side_effect
    client.read_input_registers.side_effect = lambda addr, *args, **kwargs: (
        201 if addr == error_address else original(addr, *args, **kwargs))
    with pytest.raises(ValueError, match="Fehler"):
        module.module_switch_on()
    client._delegate.write_register.assert_not_called()


@pytest.mark.parametrize("control,offset", [("heating", 2), ("hot_water", 22)])
@pytest.mark.parametrize("target", [0, 1])
def test_switch_writes_once_and_reads_delayed_status(device, control, offset, target):
    create, client, _ = device
    module = create(control=control)
    client.read_holding_registers.return_value = 1 - target
    action = module.module_switch_on if target else module.module_switch_off
    action()
    client._delegate.write_register.assert_called_once_with(200 + offset, target, unit=17)
    assert client.read_holding_registers.call_count == 2
    client.read_holding_registers.return_value = target
    action()
    assert client._delegate.write_register.call_count == 1


def test_write_exception_response_is_reported(device):
    create, client, _ = device
    module = create()
    client.read_holding_registers.return_value = 0
    client._delegate.write_register.return_value.isError.return_value = True
    with pytest.raises(IOError, match="abgelehnt"):
        module.module_switch_on()


@pytest.mark.parametrize("kwargs", [
    {"indoor_unit": -1}, {"indoor_unit": 48}, {"modbus_id": 0}, {"modbus_id": 248}, {"control": "invalid"},
])
def test_invalid_configuration(kwargs):
    with pytest.raises(ValueError):
        consumer.SamsungInterface(SamsungMimB19Configuration(**kwargs))
