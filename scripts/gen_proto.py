"""Genera gli stub gRPC Python da proto/portfolio.proto per portfolio e orders.

Uso consigliato (containerizzato, senza protoc locale):
    python scripts/gen_proto.py

Uso diretto in ambiente con grpcio-tools gia installato:
    python scripts/gen_proto.py --local
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PROTO_DIR = REPO_ROOT / "proto"
PROTO_FILE = PROTO_DIR / "portfolio.proto"
DOCKERFILE_GEN = PROTO_DIR / "Dockerfile.gen"
IMAGE_TAG = "dsbd-proto-gen:3.12"

TARGET_SERVICES = ("portfolio", "orders")
IMPORT_PATTERN = re.compile(r"^import portfolio_pb2 as portfolio__pb2$", re.MULTILINE)


def ensure_package_inits(service_dir: Path) -> Path:
    """Crea la gerarchia app/proto/__init__.py se assente."""
    app_dir = service_dir / "app"
    proto_out_dir = app_dir / "proto"
    proto_out_dir.mkdir(parents=True, exist_ok=True)

    app_init = app_dir / "__init__.py"
    if not app_init.exists():
        app_init.write_text('"""Package applicativo del microservizio."""\n', encoding="utf-8")

    proto_init = proto_out_dir / "__init__.py"
    if not proto_init.exists():
        proto_init.write_text(
            '"""Stub gRPC generati automaticamente da proto/portfolio.proto."""\n',
            encoding="utf-8",
        )

    return proto_out_dir


def patch_grpc_import(grpc_file: Path) -> None:
    """Converte l'import assoluto generato da protoc in import relativo di package."""
    content = grpc_file.read_text(encoding="utf-8")
    relative_import = "from . import portfolio_pb2 as portfolio__pb2"
    if relative_import in content:
        return

    updated, replacements = IMPORT_PATTERN.subn(relative_import, content, count=1)
    if replacements != 1:
        raise RuntimeError(
            f"Impossibile convertire l'import di portfolio_pb2 in {grpc_file}"
        )
    grpc_file.write_text(updated, encoding="utf-8")


def generate_for_service(service_name: str) -> None:
    """Compila portfolio.proto verso services/<service_name>/app/proto/."""
    service_dir = REPO_ROOT / "services" / service_name
    out_dir = ensure_package_inits(service_dir)

    cmd = [
        sys.executable,
        "-m",
        "grpc_tools.protoc",
        f"-I{PROTO_DIR}",
        f"--python_out={out_dir}",
        f"--pyi_out={out_dir}",
        f"--grpc_python_out={out_dir}",
        str(PROTO_FILE),
    ]
    subprocess.run(cmd, check=True)

    grpc_file = out_dir / "portfolio_pb2_grpc.py"
    patch_grpc_import(grpc_file)


def verify_generated_imports(service_name: str) -> None:
    """Verifica in un subprocess isolato che gli stub generati siano importabili."""
    service_dir = REPO_ROOT / "services" / service_name
    probe = (
        "from app.proto import portfolio_pb2, portfolio_pb2_grpc; "
        "req = portfolio_pb2.ApplyOrderRequest("
        "order_id='00000000-0000-4000-8000-000000000001', "
        "user_id='00000000-0000-4000-8000-000000000002', "
        "symbol='AAPL', "
        "side=portfolio_pb2.BUY, "
        "quantity=1, "
        "unit_price_scaled=100000000, "
        "price_date='2026-12-02'); "
        "resp = portfolio_pb2.ApplyOrderResponse("
        "applied=True, "
        "status=portfolio_pb2.EXECUTED, "
        "reason='', "
        "resulting_cash_scaled=0, "
        "resulting_position_qty=1); "
        "assert req.unit_price_scaled == 100000000; "
        "assert resp.status == portfolio_pb2.EXECUTED; "
        "assert hasattr(portfolio_pb2_grpc, 'PortfolioServiceStub'); "
        "assert hasattr(portfolio_pb2_grpc, 'PortfolioServiceServicer')"
    )
    subprocess.run(
        [sys.executable, "-c", probe],
        cwd=str(service_dir),
        check=True,
    )


def run_local() -> None:
    """Esegue la generazione stub con il Python corrente."""
    if not PROTO_FILE.exists():
        raise FileNotFoundError(f"File proto mancante: {PROTO_FILE}")

    for service_name in TARGET_SERVICES:
        generate_for_service(service_name)
        verify_generated_imports(service_name)
        print(f"[OK] Stub gRPC generati e verificati per {service_name}")


def run_docker() -> None:
    """Costruisce l'immagine grpcio-tools ed esegue la generazione nel container."""
    subprocess.run(
        [
            "docker",
            "build",
            "-f",
            str(DOCKERFILE_GEN),
            "-t",
            IMAGE_TAG,
            str(PROTO_DIR),
        ],
        check=True,
    )
    subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "-v",
            f"{REPO_ROOT}:/workspace",
            "-w",
            "/workspace",
            IMAGE_TAG,
        ],
        check=True,
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Genera gli stub gRPC Python da proto/portfolio.proto."
    )
    parser.add_argument(
        "--local",
        action="store_true",
        help="Usa l'interprete Python corrente invece del container Docker.",
    )
    args = parser.parse_args()

    if args.local:
        run_local()
    else:
        run_docker()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
