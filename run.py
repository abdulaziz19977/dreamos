import uvicorn
from app.main import TOKEN
if __name__ == "__main__":
    print("\n  DREAMOS running  ->  http://localhost:8000")
    print("  Phone (Tailscale) ->  http://<tailscale-ip>:8000")
    print(f"  ACCESS TOKEN      ->  {TOKEN}\n")
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000)
