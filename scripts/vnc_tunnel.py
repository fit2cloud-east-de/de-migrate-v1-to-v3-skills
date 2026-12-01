import socket, threading, time, sys, paramiko

HOST, PORT, USER, PWD = "183.131.197.246", 26000, "zj", "MaxKB@123"
LOCAL, REMOTE = 5903, ("127.0.0.1", 5903)

def main():
    cli = paramiko.SSHClient(); cli.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    cli.connect(HOST, port=PORT, username=USER, password=PWD, timeout=25,
                allow_agent=False, look_for_keys=False)
    tr = cli.get_transport()
    srv = socket.socket(); srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", LOCAL)); srv.listen(8)
    print(f"tunnel ready 127.0.0.1:{LOCAL} -> {HOST}:{REMOTE}", flush=True)
    def pipe(a, b):
        try:
            while True:
                d = a.recv(8192)
                if not d: break
                b.sendall(d)
        except Exception: pass
        finally:
            try: a.close()
            except Exception: pass
            try: b.close()
            except Exception: pass
    while True:
        conn, _ = srv.accept()
        ch = tr.open_channel("direct-tcpip", REMOTE, conn.getpeername())
        threading.Thread(target=pipe, args=(conn, ch), daemon=True).start()
        threading.Thread(target=pipe, args=(ch, conn), daemon=True).start()

if __name__ == "__main__":
    main()
