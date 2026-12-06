import grpc
import uuid

from app.observability import configure_logging, set_request_id
from app.observability.grpc_interceptors import RequestIdClientInterceptor
from app.proto import portfolio_pb2 as pb
from app.proto import portfolio_pb2_grpc as pbg

USER = "22222222-2222-4222-8222-222222222222"

logger = configure_logging("fake-orders")
set_request_id("test-req-123")
channel = grpc.intercept_channel(grpc.insecure_channel("portfolio:50051"),
                                 RequestIdClientInterceptor(logger))
stub = pbg.PortfolioServiceStub(channel)

buy = pb.ApplyOrderRequest(order_id=str(uuid.uuid4()), user_id=USER, symbol="AAPL",
                           side=pb.BUY, quantity=2, unit_price_scaled=1_500_000,
                           price_date="2026-12-03")
print("1) BUY:", stub.ApplyOrder(buy, timeout=2.0))
print("2) BUY ripetuto:", stub.ApplyOrder(buy, timeout=2.0))

sell = pb.ApplyOrderRequest(order_id=str(uuid.uuid4()), user_id=USER, symbol="AAPL",
                            side=pb.SELL, quantity=99, unit_price_scaled=1_500_000,
                            price_date="2026-12-03")
print("3) SELL eccessiva:", stub.ApplyOrder(sell, timeout=2.0))