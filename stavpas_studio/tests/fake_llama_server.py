"""Náhrada llama-server pro testy: stejné parametry a stejné API (/health,
/v1/chat/completions se streamováním), místo modelu vrací pevnou odpověď."""

import argparse
import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ANSWER = ["Tento ", "kód ", "sčítá čísla.\n\n", "```python\n", "def secti(a, b):\n",
          "    return a + b\n", "```\n"]
STARTED = time.time()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == "/health":
            ready = time.time() - STARTED > 0.5  # jako skutečný server: chvíli "načítá model"
            self.send_response(200 if ready else 503)
            self.end_headers()
            self.wfile.write(b'{"status":"ok"}' if ready else b'{"status":"loading"}')
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert body["messages"][0]["role"] == "system"
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        last = body["messages"][-1]["content"]
        tokens = list(ANSWER)
        finish = "stop"
        if "VŽDY_USEKNUTO" in body["messages"][1]["content"] or (
                "USEKNUTO" in body["messages"][1]["content"] and "useknula" not in last):
            # odpověď narazí na limit délky uprostřed kódu (model se zacyklil)
            tokens = ["```python\n", "a = int(input())\n", "print(a"] + [" + a"] * 20
            finish = "length"
        elif "useknula" in last:
            tokens = ["```python\n", "a = int(input())\n", "print(a * 2)\n", "```\n",
                      "```json\n", '[{"vstup": ["3"], "vystup": "6"}]', "\n```"]
        elif "POMALU" in last:
            tokens = ["slovo "] * 400
        elif "neprošly" in last:
            assert "očekáváno" in last
            tokens = ["```python\n", "a = int(input())\n", "b = int(input())\n", "print(a * b)\n", "```\n",
                      "```json\n", '[{"vstup": ["3", "4"], "vystup": "12"}, {"vstup": ["0", "5"], "vystup": "0"}]',
                      "\n```"]
        elif "SOUČIN" in last:  # první verze má chybu (sčítá místo násobení), testy jsou správně
            tokens = ["```python\n", "a = int(input())\n", "b = int(input())\n", "print(a + b)\n", "```\n",
                      "```json\n", '[{"vstup": ["3", "4"], "vystup": "12"}, {"vstup": ["0", "5"], "vystup": "0"}]',
                      "\n```"]
        elif "syntaktickou chybu" in last:
            tokens = ["```python\n", "a = int(input('a: '))\n", "print(a * 2)\n", "```"]
        elif "ROZBITÝ" in last:
            tokens = ["```python\n", "a = int(input('a: ')\n", "print(a * 2)\n", "```"]
        elif "Pečlivě zkontroluj" in last:
            code = last.split("```python\n", 1)[1].split("```", 1)[0]
            if "CHYBA" in last:
                code = code.replace("print(a)", "print(a, '(větší)')")
            tokens = ["```python\n", "# zkontrolováno\n", code, "```"]
        elif "vývojového diagramu" in last:
            assert "Rozhodnutí" in last or "Příkaz" in last
            tokens = ["```python\n", "r = float(input('r: '))\n", "print(3.14 * r * r)\n", "```"]
        elif "zadání" in last.lower():
            tokens = ["```python\n", "# největší ze tří čísel\n", "a = int(input('a: '))\n",
                      "b = int(input('b: '))\n", "c = int(input('c: '))\n", "print(max(a, b, c))\n", "```"]
        for tok in tokens:
            chunk = {"choices": [{"delta": {"content": tok}}]}
            self.wfile.write(("data: %s\n\n" % json.dumps(chunk)).encode())
            self.wfile.flush()
            time.sleep(0.01)
        end = {"choices": [{"delta": {}, "finish_reason": finish}]}
        self.wfile.write(("data: %s\n\n" % json.dumps(end)).encode())
        self.wfile.write(b"data: [DONE]\n\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("-m")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int)
    ap.add_argument("-c")
    ap.add_argument("-t")
    a, _ignored = ap.parse_known_args()  # -tb, -md, --spec-draft-n-max … jako skutečný server
    ThreadingHTTPServer((a.host, a.port), Handler).serve_forever()
