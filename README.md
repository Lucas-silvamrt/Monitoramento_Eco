# Eco: monitor pessoal de menções

Busca menções reais das suas marcas, classifica o sentimento, sugere respostas e gera um `dashboard.html` local. Só usa a biblioteca padrão do Python 3.9+ (sem `pip install`).

## 1. Configurar as marcas

Edite `config.json`:

```json
{
  "days": 7,
  "brands": [
    {"name": "Seu Nome", "aliases": ["@seuarroba", "seusite.com"], "exclude": ["homônimo"], "require": []}
  ],
  "feeds": [
    {"name": "Nome do podcast", "type": "Podcast", "url": "https://.../feed.xml"}
  ]
}
```

- `aliases`: outras formas de citarem você (arroba, site, apelido).
- `exclude`: palavras que descartam a menção (evita homônimos).
- `require`: se preenchido, a menção precisa conter pelo menos uma dessas palavras (útil para nomes comuns, por exemplo `["design", "freelancer"]`).
- `feeds`: RSS de podcasts, newsletters e blogs que você quer vigiar. O Eco só lê o texto do feed (título e descrição), não transcreve áudio.

## 2. Rodar (PowerShell, na pasta do projeto)

```powershell
python eco.py run --open
```

Sem IA (palavras-chave): `python eco.py run --no-ai`.

## 3. IA para sentimento e respostas (opcional)

Crie uma chave em console.anthropic.com (a API é cobrada à parte da assinatura do Claude) e defina:

```powershell
setx ANTHROPIC_API_KEY "sua-chave"
```

Feche e abra o terminal. Sem a chave, o Eco classifica por palavras-chave e usa respostas-modelo. O modelo pode ser trocado com a variável `ECO_MODEL`. `--limit N` controla quantas menções novas por marca vão para a IA a cada execução (padrão 40).

## 4. Automatizar todo dia às 8h

```powershell
schtasks /Create /SC DAILY /ST 08:00 /TN EcoMonitor /TR "python C:\caminho\eco-monitor\eco.py run"
```

Se `python` não for reconhecido pelo agendador, use o caminho completo de `where python`.

## Fontes e limites

- Google Notícias (RSS), Hacker News (API pública), Reddit (RSS) e os feeds que você configurar.
- Instagram, X, LinkedIn e TikTok não entram: não oferecem busca pública gratuita e estável.
- O Reddit às vezes bloqueia pedidos automáticos; nesse caso o Eco avisa e segue com as outras fontes.
- O texto das menções vem da internet e é tratado como dado, mas a IA pode errar. Revise antes de responder.
- Os dados ficam em `eco.db` na sua máquina. O marcador "resolvida" fica no navegador.

---

# Versão DevOps: Docker, Kubernetes e observabilidade

## Arquitetura

```
CronJob (coleta a cada hora) ──► PostgreSQL ◄── eco-web (2 a 6 réplicas, HPA)
                                                   │  /  /health  /metrics
                                         Prometheus ◄┘──► Grafana
```

- **Coleta** (`eco.py run`): busca nas fontes, classifica e grava no banco. No Kubernetes roda como `CronJob`; no Compose, como um laço de hora em hora.
- **Web** (`server.py`): serve o dashboard em `/`, a saúde em `/health` (probes) e as métricas em `/metrics`. Não guarda estado, então escala com réplicas.
- **Banco**: PostgreSQL quando existe `DATABASE_URL`; sem ela, o Eco usa SQLite local como antes.

## Docker Compose (local)

```powershell
docker compose up --build
```

| Serviço | Endereço |
|---|---|
| Dashboard | http://localhost:8000 |
| Prometheus | http://localhost:9090 |
| Grafana (admin / admin) | http://localhost:3000, painel "Eco" |

Para usar IA na classificação: `$env:ANTHROPIC_API_KEY="sua-chave"` antes do `docker compose up`.
As marcas ficam no `config.json` (rebuild da imagem ao mudar).

## Kubernetes

1. Troque o endereço da imagem em `k8s/eco.yaml` (duas ocorrências) e as senhas do `Secret`.
2. Edite as marcas no `ConfigMap` do mesmo arquivo.
3. Aplique: `kubectl apply -f k8s/eco.yaml`
4. Acesse: `kubectl -n eco port-forward svc/eco-web 8080:80` e abra http://localhost:8080
5. Teste a coleta sem esperar a hora cheia: `kubectl -n eco create job --from=cronjob/eco-collector coleta-manual`

6. Suba o monitoramento: `kubectl apply -f k8s/observabilidade.yaml` e, em dois terminais separados:
   - `kubectl -n eco port-forward svc/prometheus 9090:9090` e abra http://localhost:9090/targets (os pods do `eco-web` devem estar UP);
   - `kubectl -n eco port-forward svc/grafana 3000:3000` e abra http://localhost:3000 (admin / senha do `Secret` `grafana-admin`), painel "Eco".

Escalabilidade: o `HorizontalPodAutoscaler` mantém de 2 a 6 réplicas do `eco-web` (CPU 70%) e exige metrics-server no cluster. Os pods têm `requests/limits`, rodam sem root e com sistema de arquivos somente leitura.

## Observabilidade

- **Logs**: JSON, um evento por linha (`ECO_LOG_JSON=1`), com marca, fonte e itens.
- **Métricas** (`/metrics`): `eco_http_requests_total`, `eco_mentions` (por marca e sentimento), `eco_source_up`, `eco_source_items`, `eco_source_seconds`, `eco_last_run_timestamp_seconds`, `eco_uptime_seconds`.
- **Saúde**: `/health` consulta o banco; é usado nas probes `readiness` e `liveness`.
- **Painel**: `observability/grafana/eco.json`, já provisionado no Compose.
- **No Kubernetes**, `k8s/observabilidade.yaml` sobe o Prometheus e o Grafana no namespace `eco`. O Prometheus descobre sozinho cada pod do `eco-web` pelas anotações `prometheus.io/*` (permissão mínima: um `Role` que só lê pods do namespace), e o Grafana já vem com o mesmo painel do Compose.

## CI (GitHub Actions)

A cada push: roda os testes (`python -m unittest`), valida os manifestos com kubeconform e constrói a imagem. Na branch `main`, publica a imagem no GitHub Container Registry (`ghcr.io/<usuario>/<repositorio>`).

## Limites conhecidos

- No Kubernetes, o Prometheus guarda 7 dias de histórico em disco temporário (`emptyDir`): se o pod reiniciar, o histórico se perde. O Grafana também não persiste alterações feitas na interface.
- O Postgres do Kubernetes é uma instância única com volume (suficiente para estudo). Em produção, use um banco gerenciado.
- As senhas do `Secret` são de exemplo. Não suba senhas reais para o GitHub.
