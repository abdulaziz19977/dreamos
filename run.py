import os
import uvicorn
from app.main import TOKEN
if __name__ == "__main__":
    host = os.environ.get("DREAMOS_HOST", "0.0.0.0")   # 127.0.0.1 = this PC only (laptops); 0.0.0.0 = reachable from phone via Tailscale/LAN
    port = int(os.environ.get("DREAMOS_PORT", "8000"))
    print(f"\n  DREAMOS running  ->  http://localhost:{port}   (listening on {host})")
    if host != "127.0.0.1":
        print(f"  Phone (Tailscale) ->  http://<tailscale-ip>:{port}")
    print(f"  ACCESS TOKEN      ->  {TOKEN}\n")
    uvicorn.run("app.main:app", host=host, port=port)
