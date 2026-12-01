from typing import Optional, Tuple

from control.consumer.consumer_data import ConsumerUsage
from helpermodules.auto_str import auto_str
from modules.common.consumer_setup import ConsumerSetup
from ..vendor import vendor_descriptor


@auto_str
class SamsungMimB19Configuration:
    def __init__(self,
                 ip_address: Optional[str] = None,
                 port: int = 502,
                 modbus_id: int = 1,
                 indoor_unit: int = 0,
                 control: str = "heating"):
        self.ip_address = ip_address
        self.port = port
        self.modbus_id = modbus_id
        self.indoor_unit = indoor_unit
        self.control = control


@auto_str
class SamsungMimB19(ConsumerSetup[SamsungMimB19Configuration]):
    def __init__(self,
                 name: str = "Samsung Wärmepumpe (MIM-B19N/B19NT)",
                 type: str = "samsung_mim_b19",
                 id: int = 0,
                 configuration: Optional[SamsungMimB19Configuration] = None,
                 usage: Tuple[ConsumerUsage, ...] = (ConsumerUsage.SUSPENDABLE_ONOFF,
                                                     ConsumerUsage.METER_ONLY),
                 **kwargs) -> None:
        super().__init__(name, type, id, vendor=vendor_descriptor.configuration_factory().type,
                         configuration=configuration or SamsungMimB19Configuration(), usage=usage, **kwargs)
