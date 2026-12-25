#!/usr/bin/env python3
import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("-m", dest="model")
    parser.add_argument("--host")
    parser.add_argument("--port", type=int)
    parser.add_argument("--alias")
    parser.add_argument("--ctx-size")
    parser.add_argument("--threads")
    parser.add_argument("--parallel")
    parser.add_argument("--embeddings", action="store_true")
    parser.add_argument("--pooling")
    parser.add_argument("--served-model-name")
    parser.add_argument("--max-model-len")
    parser.add_argument("--gpu-memory-utilization")
    parser.add_argument("--dtype")
    parser.add_argument("--tensor-parallel-size")
    parser.add_argument("--max-num-seqs")
    parser.add_argument("--quantization")
    args, _ = parser.parse_known_args()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            return

        def do_GET(self):
            if self.path == "/health":
                body = json.dumps({"status": "ok"}).encode()
                self.send_response(200)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(404)
            self.end_headers()

        def do_POST(self):
            length = int(self.headers.get("content-length", "0"))
            payload = json.loads(self.rfile.read(length) or b"{}")
            if self.path == "/v1/chat/completions":
                model = args.alias or args.served_model_name or "unknown"
                if payload.get("stream"):
                    self.send_response(200)
                    self.send_header("content-type", "text/event-stream")
                    self.end_headers()
                    for token in ["hel", "lo"]:
                        chunk = {
                            "choices": [{"index": 0, "delta": {"content": token}}],
                            "model": model,
                        }
                        self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
                    self.wfile.write(b"data: [DONE]\n\n")
                    return
                body = json.dumps(
                    {"model": model, "choices": [{"message": {"content": "hello"}}]}
                ).encode()
                self.send_response(200)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path == "/v1/embeddings":
                body = json.dumps(
                    {"model": args.alias, "data": [{"embedding": [0.1]}]}
                ).encode()
                self.send_response(200)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(404)
            self.end_headers()

    server = ThreadingHTTPServer((args.host or "127.0.0.1", args.port), Handler)
    server.serve_forever()


if __name__ == "__main__":
    main()
