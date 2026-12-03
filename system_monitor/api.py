from datetime import timezone
from ipaddress import ip_address
import socket
from threading import Thread

from fastapi import Depends, FastAPI, HTTPException, Request
import psutil
import uvicorn

from system_monitor.metrics import Disk, Snapshot


def status_payload(snapshot: Snapshot, disk: Disk | None) -> dict:
    return {
        "computerName": snapshot.computer,
        "timestamp": snapshot.collected_at.astimezone(timezone.utc).isoformat(),
        "cpu": {
            "model": snapshot.cpu_model,
            "logicalCores": snapshot.logical_cores,
            "usagePercent": snapshot.cpu_percent,
        },
        "memory": {
            "totalBytes": snapshot.memory_total,
            "usedBytes": snapshot.memory_used,
            "usagePercent": snapshot.memory_percent,
        },
        "disk": {
            "name": disk.mount,
            "totalBytes": disk.total,
            "freeBytes": disk.free,
            "usagePercent": disk.percent,
        } if disk else None,
    }


def require_local_client(request: Request) -> None:
    peer = ip_address(request.client.host) if request.client else None
    if peer is None or not (peer.is_private or peer.is_loopback or peer.is_link_local):
        raise HTTPException(status_code=403, detail="Показатели доступны в локальной сети.")


def create_app(current_status) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, dependencies=[Depends(require_local_client)])

    @app.get("/api/status")
    def status():
        payload = current_status()
        if payload is None:
            raise HTTPException(status_code=503, detail="Ожидается первый замер.")
        return payload

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    return app


def local_addresses() -> list[str]:
    addresses = set()
    for entries in psutil.net_if_addrs().values():
        for entry in entries:
            if entry.family == socket.AF_INET:
                address = ip_address(entry.address)
                if address.is_private and not (address.is_loopback or address.is_link_local):
                    addresses.add(str(address))
    return sorted(addresses)


class StatusServer:
    def __init__(self, current_status, port: int, share_on_lan: bool = False):
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.host = "0.0.0.0" if share_on_lan else "127.0.0.1"
        try:
            self.socket.bind((self.host, port))
        except OSError:
            self.socket.close()
            raise
        self.port = self.socket.getsockname()[1]
        self.server = uvicorn.Server(uvicorn.Config(
            create_app(current_status), host=self.host, port=self.port, proxy_headers=False,
            access_log=False, log_level="warning", timeout_graceful_shutdown=1,
        ))
        self.thread = Thread(target=self.server.run, kwargs={"sockets": [self.socket]}, daemon=True, name="status-api")
        self.thread.start()

    def close(self):
        self.server.should_exit = True
        self.thread.join(timeout=2)
        self.socket.close()
