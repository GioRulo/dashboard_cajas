import socket
import threading
import sys

def forward(src, dst):
    try:
        while True:
            data = src.recv(4096)
            if not data:
                break
            dst.sendall(data)
    except:
        pass
    finally:
        try:
            src.close()
        except:
            pass
        try:
            dst.close()
        except:
            pass

def handle(client, host, port):
    try:
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.connect((host, port))
        t1 = threading.Thread(target=forward, args=(client, server), daemon=True)
        t2 = threading.Thread(target=forward, args=(server, client), daemon=True)
        t1.start()
        t2.start()
    except Exception as e:
        try:
            client.close()
        except:
            pass

def main():
    listen_port = int(sys.argv[1])
    target_host = "127.0.0.1"
    target_port = int(sys.argv[2])

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("0.0.0.0", listen_port))
    sock.listen(200)
    print(f"[port_forward] {listen_port} -> {target_host}:{target_port}", flush=True)

    while True:
        client, _ = sock.accept()
        t = threading.Thread(target=handle, args=(client, target_host, target_port), daemon=True)
        t.start()

if __name__ == "__main__":
    main()
