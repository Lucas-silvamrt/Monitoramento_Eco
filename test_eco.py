import json, os, pathlib, tempfile, threading, unittest, urllib.error, urllib.request
import http.server
from email.utils import formatdate

import eco, server

HOJE = formatdate(usegmt=True)
RSS = ("""<?xml version="1.0"?><rss><channel>
<item><title>Nubank lanca cartao - Folha</title><link>https://ex.com/a</link><pubDate>%s</pubDate><description>Recomendo, excelente</description></item>
<item><title>Cliente reclama de golpe no Nubank</title><link>https://ex.com/b</link><pubDate>%s</pubDate><description>fraude</description></item>
<item><title>Outro assunto</title><link>https://ex.com/c</link><pubDate>%s</pubDate><description>nada</description></item>
</channel></rss>""" % (HOJE, HOJE, HOJE)).encode()


def fake_get(url, headers=None, timeout=25):
    if "news.google" in url:
        return RSS
    raise OSError("offline")


class EcoTests(unittest.TestCase):
    def setUp(self):
        os.environ.pop("DATABASE_URL", None)
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        eco.DBF, eco.CFG, eco.OUT = self.tmp / "eco.db", self.tmp / "c.json", self.tmp / "d.html"
        eco.get = fake_get

    def busca(self, brand):
        eco.CFG.write_text(json.dumps({"brands": [{"name": brand}]}))
        eco.run(False, 5)

    def test_parse_e_filtro(self):
        itens = eco.parse_feed(RSS)
        self.assertEqual(len(itens), 3)
        b = {"terms": ["Nubank"]}
        self.assertEqual([eco.matches(b, i) for i in itens], [True, True, False])
        self.assertFalse(eco.matches({"terms": ["Nubank"], "exclude": ["golpe"]}, itens[1]))

    def test_sentimento_por_palavras(self):
        itens = eco.parse_feed(RSS)
        self.assertEqual(eco.classify_lex(itens[0])["sentiment"], "pos")
        self.assertEqual(eco.classify_lex(itens[1])["sentiment"], "neg")

    def test_dashboard_so_da_busca_atual(self):
        self.busca("Nubank")
        db = eco.connect(init=False)
        self.assertEqual(len(db.rows("SELECT * FROM mentions")), 2)
        self.busca("Inexistente")
        self.assertNotIn("Nubank", eco.render(eco.connect(init=False)).split("var D=")[1].split(",SN=")[0])

    def test_metricas(self):
        self.busca("Nubank")
        m = server.metrics()
        self.assertIn('eco_mentions{brand="Nubank",sentiment="pos"} 1', m)
        self.assertIn('eco_source_up{brand="Nubank",source="google"} 1', m)
        self.assertIn('eco_source_up{brand="Nubank",source="hn"} 0', m)
        self.assertIn("eco_last_run_timestamp_seconds", m)

    def test_endpoints(self):
        self.busca("Nubank")
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = "http://127.0.0.1:%d" % srv.server_address[1]
        self.assertEqual(urllib.request.urlopen(base + "/health").read(), b"ok")
        self.assertIn(b"eco_http_requests_total", urllib.request.urlopen(base + "/metrics").read())
        self.assertIn(b"<html", urllib.request.urlopen(base + "/").read())
        with self.assertRaises(urllib.error.HTTPError) as c:
            urllib.request.urlopen(base + "/config.json")
        self.assertEqual(c.exception.code, 404)
        srv.shutdown()


if __name__ == "__main__":
    unittest.main()
