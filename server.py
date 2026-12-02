#!/usr/bin/env python3
"""Servidor web do Eco: dashboard em /, saúde em /health e métricas Prometheus em /metrics."""
import http.server, os, signal, sys, threading, time
from collections import Counter
from datetime import datetime

import eco

REQS, LOCK, START = Counter(), threading.Lock(), time.time()


def lab(v):
    return str(v).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


def metrics():
    db = eco.connect(init=False)
    try:
        run = eco.latest_run(db)
        out = []

        def m(name, kind, ajuda, rows):
            out.append("# HELP %s %s\n# TYPE %s %s" % (name, ajuda, name, kind))
            for lb, v in rows:
                l = ",".join('%s="%s"' % (k, lab(x)) for k, x in lb.items())
                out.append("%s%s %s" % (name, "{%s}" % l if l else "", v))

        with LOCK:
            reqs = list(REQS.items())
        m("eco_http_requests_total", "counter", "Requisições HTTP",
          [({"path": p, "status": s}, n) for (p, s), n in reqs])
        m("eco_uptime_seconds", "gauge", "Tempo no ar", [({}, round(time.time() - START))])
        cnt = db.rows("SELECT brand, sentiment, COUNT(*) AS n FROM mentions WHERE ignored=0 AND run=? "
                      "GROUP BY brand, sentiment", (run,)) if run else []
        m("eco_mentions", "gauge", "Menções da última busca",
          [({"brand": r["brand"], "sentiment": r["sentiment"]}, r["n"]) for r in cnt])
        src = db.rows("SELECT brand, source, items, ok, seconds FROM runs WHERE run=?", (run,)) if run else []
        for nome, col, ajuda in (("eco_source_items", "items", "Itens por fonte na última busca"),
                                 ("eco_source_up", "ok", "1 se a fonte respondeu na última busca"),
                                 ("eco_source_seconds", "seconds", "Duração da consulta à fonte")):
            m(nome, "gauge", ajuda, [({"brand": r["brand"], "source": r["source"]}, r[col]) for r in src])
        ts = datetime.fromisoformat(run).timestamp() if run else 0
        m("eco_last_run_timestamp_seconds", "gauge", "Início da última busca", [({}, round(ts))])
        return "\n".join(out) + "\n"
    finally:
        db.close()


class Handler(http.server.BaseHTTPRequestHandler):
    def reply(self, code, body, ctype="text/plain; charset=utf-8"):
        b = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        t0, path, code = time.time(), self.path.split("?")[0], 200
        try:
            if path == "/":
                db = eco.connect(init=False)
                try:
                    body = eco.render(db)
                finally:
                    db.close()
                self.reply(200, body, "text/html; charset=utf-8")
            elif path == "/health":
                db = eco.connect(init=False)
                db.execute("SELECT 1")
                db.close()
                self.reply(200, "ok")
            elif path == "/metrics":
                self.reply(200, metrics(), "text/plain; version=0.0.4; charset=utf-8")
            else:
                code = 404
                self.reply(404, "não encontrado")
        except Exception as e:
            code = 500
            eco.log("erro: %s" % e, level="error", path=path)
            try:
                self.reply(500, "erro interno")
            except Exception:
                pass
        label = path if path in ("/", "/health", "/metrics") else "outro"
        with LOCK:
            REQS[(label, code)] += 1
        eco.log("GET %s %d" % (path, code), path=path, status=code, ms=round((time.time() - t0) * 1000))

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    for _ in range(20):  # espera o banco subir
        try:
            eco.connect().close()
            break
        except Exception as e:
            eco.log("banco indisponível: %s" % e, level="warning")
            time.sleep(3)
    else:
        sys.exit(1)
    port = int(os.environ.get("PORT", "8000"))
    srv = http.server.ThreadingHTTPServer(("0.0.0.0", port), Handler)
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=srv.shutdown).start())
    eco.log("Eco no ar na porta %d" % port, port=port)
    srv.serve_forever()
