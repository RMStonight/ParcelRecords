"""Shared choices for record forms and the service write boundary."""

CARRIER_NAMES = (
    "顺丰速运", "京东快递", "跨越速运", "中通快递", "申通快递", "圆通快递",
    "韵达快递", "极兔快递", "邮政快递", "EMS", "德邦快递", "其他快递",
)
CARRIER_CHOICES = tuple((name, name) for name in CARRIER_NAMES)
