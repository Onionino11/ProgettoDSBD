from google.protobuf.internal import enum_type_wrapper as _enum_type_wrapper
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class OrderSide(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    ORDER_SIDE_UNSPECIFIED: _ClassVar[OrderSide]
    BUY: _ClassVar[OrderSide]
    SELL: _ClassVar[OrderSide]

class OrderApplyStatus(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    ORDER_APPLY_STATUS_UNSPECIFIED: _ClassVar[OrderApplyStatus]
    EXECUTED: _ClassVar[OrderApplyStatus]
    REJECTED: _ClassVar[OrderApplyStatus]
ORDER_SIDE_UNSPECIFIED: OrderSide
BUY: OrderSide
SELL: OrderSide
ORDER_APPLY_STATUS_UNSPECIFIED: OrderApplyStatus
EXECUTED: OrderApplyStatus
REJECTED: OrderApplyStatus

class ApplyOrderRequest(_message.Message):
    __slots__ = ("order_id", "user_id", "symbol", "side", "quantity", "unit_price_scaled", "price_date")
    ORDER_ID_FIELD_NUMBER: _ClassVar[int]
    USER_ID_FIELD_NUMBER: _ClassVar[int]
    SYMBOL_FIELD_NUMBER: _ClassVar[int]
    SIDE_FIELD_NUMBER: _ClassVar[int]
    QUANTITY_FIELD_NUMBER: _ClassVar[int]
    UNIT_PRICE_SCALED_FIELD_NUMBER: _ClassVar[int]
    PRICE_DATE_FIELD_NUMBER: _ClassVar[int]
    order_id: str
    user_id: str
    symbol: str
    side: OrderSide
    quantity: int
    unit_price_scaled: int
    price_date: str
    def __init__(self, order_id: _Optional[str] = ..., user_id: _Optional[str] = ..., symbol: _Optional[str] = ..., side: _Optional[_Union[OrderSide, str]] = ..., quantity: _Optional[int] = ..., unit_price_scaled: _Optional[int] = ..., price_date: _Optional[str] = ...) -> None: ...

class ApplyOrderResponse(_message.Message):
    __slots__ = ("applied", "status", "reason", "resulting_cash_scaled", "resulting_position_qty")
    APPLIED_FIELD_NUMBER: _ClassVar[int]
    STATUS_FIELD_NUMBER: _ClassVar[int]
    REASON_FIELD_NUMBER: _ClassVar[int]
    RESULTING_CASH_SCALED_FIELD_NUMBER: _ClassVar[int]
    RESULTING_POSITION_QTY_FIELD_NUMBER: _ClassVar[int]
    applied: bool
    status: OrderApplyStatus
    reason: str
    resulting_cash_scaled: int
    resulting_position_qty: int
    def __init__(self, applied: _Optional[bool] = ..., status: _Optional[_Union[OrderApplyStatus, str]] = ..., reason: _Optional[str] = ..., resulting_cash_scaled: _Optional[int] = ..., resulting_position_qty: _Optional[int] = ...) -> None: ...
