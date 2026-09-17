"""Two real guest clients must connect before either receives a reply."""
import socket
import threading
from run import guest_test, do


def run():
    do.BUILD.mkdir(parents=True, exist_ok=True)
    errors = []
    together = threading.Barrier(2)
    closed = threading.Event()
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(2)
        listener.settimeout(30)
        port = listener.getsockname()[1]

        def serve(connection):
            try:
                with connection:
                    connection.settimeout(30)
                    identity = connection.recv(1)
                    assert identity in (b"\x01", b"\x02")
                    together.wait(30)
                    connection.sendall(bytes([identity[0] + 10]))
                    if identity == b"\x01":
                        assert connection.recv(1) == b""
                        closed.set()
                    else:
                        assert closed.wait(30)
                        connection.sendall(b"\x63")
                        assert connection.recv(1) == b""
            except Exception as error:
                errors.append(repr(error))

        def accept():
            workers = []
            try:
                for _ in range(2):
                    connection, _ = listener.accept()
                    worker = threading.Thread(target=serve, args=(connection,), daemon=True)
                    worker.start()
                    workers.append(worker)
                for worker in workers:
                    worker.join(35)
                    if worker.is_alive():
                        errors.append("connection worker did not finish")
            except Exception as error:
                errors.append(repr(error))

        server = threading.Thread(target=accept, daemon=True)
        server.start()
        result = guest_test("sw/user/echo", "echo.t27", "modems",
                            "independent modem checks passed", f"\nconst TEST_PORT = {port}\n")
        server.join(35)
        if server.is_alive() or errors:
            print("FAIL modem server:", errors)
            return 1
        return result


if __name__ == "__main__":
    raise SystemExit(run())
