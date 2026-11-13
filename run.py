import os, sys, time, subprocess
if sys.stdout is None or sys.stderr is None:      # started without a console (Windows pythonw / autostart): log to a file
    _d = os.environ.get("DREAMOS_DATA") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
    os.makedirs(_d, exist_ok=True)
    _log = open(os.path.join(_d, "server.log"), "a", buffering=1, encoding="utf-8")
    sys.stdout = sys.stdout or _log
    sys.stderr = sys.stderr or _log


def serve():
    import uvicorn
    from app.main import TOKEN
    host = os.environ.get("DREAMOS_HOST", "0.0.0.0")   # 127.0.0.1 = this PC only (laptops); 0.0.0.0 = reachable from phone via Tailscale/LAN
    port = int(os.environ.get("DREAMOS_PORT", "8000"))
    print(f"\n  DREAMOS running  ->  http://localhost:{port}   (listening on {host})")
    if host != "127.0.0.1":
        print(f"  Phone (Tailscale) ->  http://<tailscale-ip>:{port}")
    print(f"  ACCESS TOKEN      ->  {TOKEN}\n")
    uvicorn.run("app.main:app", host=host, port=port)


def supervise():
    """Keep the server alive: if it crashes (e.g. a voice / AI library dies), start it again by itself.
    systemd already does this on Linux (Restart=on-failure), so this runs on Windows and plain `python run.py`."""
    crashes = []
    kw = {"creationflags": 0x08000000} if os.name == "nt" else {}          # CREATE_NO_WINDOW
    while True:
        t0 = time.time()
        p = subprocess.Popen([sys.executable, os.path.abspath(__file__)], env={**os.environ, "DREAMOS_CHILD": "1"},
                             stdout=sys.stdout if sys.stdout and hasattr(sys.stdout, "fileno") else None,
                             stderr=sys.stderr if sys.stderr and hasattr(sys.stderr, "fileno") else None, **kw)
        try:
            rc = p.wait()
        except KeyboardInterrupt:
            p.terminate()
            return
        if rc == 0:
            return                                                       # stopped on purpose
        crashes = [c for c in crashes if time.time() - c < 300] + [time.time()]
        print(f"[DreamOS] server bondho hoye gelo (exit {rc}, {round(time.time() - t0)} sec cholechhilo) — abar chalu korchhi", flush=True)
        time.sleep(30 if len(crashes) >= 5 else 2)                        # crash loop: slow down, do not spin


if __name__ == "__main__":
    if os.environ.get("DREAMOS_CHILD") == "1" or os.environ.get("INVOCATION_ID") or os.environ.get("DREAMOS_SUPERVISE") == "0":
        serve()
    else:
        supervise()
