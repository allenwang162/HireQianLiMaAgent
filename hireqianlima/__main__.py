"""Single-command local launcher."""
import argparse
import uvicorn


def main():
    parser = argparse.ArgumentParser(description="Start HireQianLiMa on loopback.")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Port must be between 1 and 65535.")
    print(f"HireQianLiMa dashboard: http://127.0.0.1:{args.port}", flush=True)
    uvicorn.run("backend.main:app", host="127.0.0.1", port=args.port, access_log=False)


if __name__ == "__main__":
    main()
