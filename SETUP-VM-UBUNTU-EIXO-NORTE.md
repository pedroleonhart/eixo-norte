# Eixo Norte (VALE / Carajás) — Setup completo numa VM Ubuntu do zero

Guia de instalação **passo a passo** para subir o Dashboard de Monitoramento do **Eixo Norte**
(Daily Pulse da Região dos Carajás — Parauapebas, Ourilândia do Norte, Curionópolis, Canaã dos
Carajás, Eldorado do Carajás e Marabá; mineração / VALE / EFC) numa **VM Linux Ubuntu**, do zero,
de forma **autônoma e independente** — sem depender do GitHub Actions.

A automação roda diretamente na VM via **systemd timers** (recomendado) ou **cron**
(alternativa). O frontend é servido por **NGINX** e o pipeline Python
(`monitor_daily_dashboard_blocks.py`) atualiza `output/dashboard_state.json` duas vezes ao dia
(08:00 e 16:00 BRT).

> Testado em **Ubuntu 22.04 / 24.04 LTS**. Use um usuário com `sudo`.
> Em todos os comandos, substitua `SEU_USUARIO` pelo login real e ajuste o domínio/IP.

---

## Fontes e recorte monitorados (parâmetros do Eixo Norte)

| Fonte | ID | Tipo | URL |
|-------|-----|------|-----|
| INMET - Avisos | `inmet_avisos` | Climático | https://avisos.inmet.gov.br/ |
| Portal CR2 - Leis Eldorado | `portalcr2_eldorado_leis` | Político-institucional | https://www.portalcr2.com.br/leis-e-atos/leis-eldorado-do-carajas |
| Repórter Brasil - Mineração | `reporter_brasil_mineracao` | Mídia / Crise | https://reporterbrasil.org.br/tags/mineracao/ |
| INFOPEBAS (Instagram) | `ig_infopebas` | Instagram (stub) | https://www.instagram.com/infopebas/ |
| Metabase Carajás (Instagram) | `ig_metabase_carajas` | Instagram (stub) | https://www.instagram.com/metabasecarajas/ |
| Câmara de Parauapebas (Instagram) | `ig_camara_parauapebas` | Instagram (stub) | https://www.instagram.com/camaradeparauapebas/ |

- **Municípios do recorte:** Parauapebas, Ourilândia do Norte, Curionópolis, Canaã dos Carajás,
  Eldorado do Carajás, Marabá (todos no Pará).
- **Categorias de evento (tipos exatos esperados pelo front):** `Climático`, `Político`,
  `Operacional`, `Social / Fiscalização`.
- **Janela padrão:** 30 dias.

---

## Arquitetura na VM

```text
┌─────────────────────────────────────────────────────────────────┐
│  VM Ubuntu                                                        │
│                                                                  │
│  systemd timer (08:00 / 16:00 BRT)                               │
│        │                                                         │
│        ▼                                                         │
│  monitor_daily_dashboard_blocks.py ─► output/dashboard_state.json│
│                                       output/dashboard_events_raw.csv│
│        ▲                                │                        │
│  venv Python (requests,                 │ lê (no-store)           │
│  beautifulsoup4, PyYAML)                ▼                        │
│                                   NGINX (porta 80)                │
│                                   serve index.html + output/      │
└─────────────────────────────────────────────────────────────────┘
```

- O **pipeline** coleta INMET / Portal CR2 / Repórter Brasil, classifica por palavras-chave,
  infere município e coordenadas, deduplica, filtra a janela de 30 dias e grava
  `dashboard_state.json` **no formato exato que o `index.html` consome**
  (`{ "validatedSources": N, "events": [...] }`).
- O **NGINX** serve o `index.html` e a pasta `output/` na porta 80.
- O **systemd timer** dispara o pipeline nos horários programados, de forma autônoma,
  e volta sozinho após reboot da VM.

---

## Estrutura final do projeto

```text
/opt/eixo-norte/
├── index.html                          ← dashboard (frontend)
├── monitor_daily_dashboard_blocks.py   ← pipeline de coleta/consolidação (Eixo Norte)
├── requirements.txt                    ← dependências Python
├── sources.yaml                        ← fontes + recorte territorial
├── keywords.yaml                       ← regras de classificação
├── .venv/                              ← ambiente virtual Python (criado no setup)
├── logs/
│   └── monitor.log                     ← log das execuções
└── output/                             ← gerado pelo pipeline
    ├── dashboard_state.json            ← consumido pelo index.html
    └── dashboard_events_raw.csv
```

---

## Passo 1 — Atualizar o sistema e instalar pacotes-base

```bash
sudo apt update && sudo apt upgrade -y

sudo apt install -y \
  python3 python3-venv python3-pip \
  git nginx curl unzip tzdata ca-certificates
```

Defina o fuso horário para Brasília (garante que os horários do timer batam com BRT):

```bash
sudo timedatectl set-timezone America/Sao_Paulo
timedatectl    # confira: "Time zone: America/Sao_Paulo (-03)"
```

---

## Passo 2 — Criar a pasta do projeto

```bash
sudo mkdir -p /opt/eixo-norte
sudo chown -R "$USER":"$USER" /opt/eixo-norte
cd /opt/eixo-norte
mkdir -p logs output
```

---

## Passo 3 — Colocar os arquivos do projeto na VM

Use a opção que preferir.

### Opção A — Clonar do GitHub (se o projeto já está versionado)

```bash
cd /opt
git clone https://github.com/SEU_USUARIO/dashboard-eixo-norte.git eixo-norte
cd eixo-norte
```

### Opção B — Enviar o `.zip` do projeto e descompactar

Do seu computador local:

```bash
# rode no SEU computador (não na VM)
scp dashboard-eixo-norte.zip SEU_USUARIO@IP_DA_VM:/opt/eixo-norte/
```

Na VM:

```bash
cd /opt/eixo-norte
unzip -o dashboard-eixo-norte.zip
```

### Opção C — Criar os arquivos manualmente

Crie o `index.html` (dashboard do Eixo Norte) e o pipeline `monitor_daily_dashboard_blocks.py`
com o conteúdo da thread do projeto. Os arquivos de configuração (`sources.yaml` e
`keywords.yaml`) já estão prontos para colar no **Passo 5**.

> O `monitor_daily_dashboard_blocks.py` é o coração da automação. Ele lê `sources.yaml` e
> `keywords.yaml`, gera `output/dashboard_state.json` (no formato `validatedSources` + `events`
> que o front espera) e `output/dashboard_events_raw.csv`.

---

## Passo 4 — Criar o ambiente virtual e instalar dependências

```bash
cd /opt/eixo-norte
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
```

Crie o `requirements.txt`:

```bash
cat > requirements.txt <<'EOF'
requests>=2.31
beautifulsoup4>=4.12
PyYAML>=6.0
EOF
```

Instale:

```bash
pip install -r requirements.txt
```

Teste o pipeline manualmente (gera os arquivos em `output/`):

```bash
python monitor_daily_dashboard_blocks.py
ls -la output/
# Deve aparecer dashboard_state.json e dashboard_events_raw.csv
```

Saia do venv quando terminar o teste manual (`deactivate`).

---

## Passo 5 — Arquivos de configuração do Eixo Norte

`sources.yaml` — fontes, recorte territorial e janela:

```bash
cat > /opt/eixo-norte/sources.yaml <<'EOF'
default_window_days: 30

# Municípios do recorte (Região dos Carajás / Sudeste do Pará)
territory_municipalities:
  - Parauapebas
  - Ourilândia do Norte
  - Curionópolis
  - Canaã dos Carajás
  - Eldorado do Carajás
  - Marabá

territory_keywords:
  - Carajás
  - Parauapebas
  - Ourilândia
  - Curionópolis
  - Canaã
  - Eldorado do Carajás
  - Marabá
  - Sudeste do Pará
  - Pará

sources:
  - name: "INMET - Avisos"
    id: "inmet_avisos"
    type: "climatico"
    category_hint: "Climático"
    enabled: true
    url: "https://avisos.inmet.gov.br/"
    weight: 1.0

  - name: "Portal CR2 - Leis Eldorado"
    id: "portalcr2_eldorado_leis"
    type: "politico_institucional"
    category_hint: "Político local"
    enabled: true
    url: "https://www.portalcr2.com.br/leis-e-atos/leis-eldorado-do-carajas"
    weight: 1.0

  - name: "Repórter Brasil - Mineração"
    id: "reporter_brasil_mineracao"
    type: "midia"
    category_hint: "Crise"
    enabled: true
    url: "https://reporterbrasil.org.br/tags/mineracao/"
    weight: 1.0

  # Instagram – stubs (coleta real a implementar depois)
  - name: "INFOPEBAS Instagram"
    id: "ig_infopebas"
    type: "instagram"
    category_hint: "Crise"
    enabled: true
    url: "https://www.instagram.com/infopebas/"

  - name: "Metabase Carajás Instagram"
    id: "ig_metabase_carajas"
    type: "instagram"
    category_hint: "Crise"
    enabled: true
    url: "https://www.instagram.com/metabasecarajas/"

  - name: "Câmara de Parauapebas Instagram"
    id: "ig_camara_parauapebas"
    type: "instagram"
    category_hint: "Político local"
    enabled: true
    url: "https://www.instagram.com/camaradeparauapebas/"
EOF
```

`keywords.yaml` — regras de classificação (operacional / crise / político / climático / gerais):

```bash
cat > /opt/eixo-norte/keywords.yaml <<'EOF'
keywords_operacional:
  - VALE
  - S11D
  - EFC
  - ferrovia
  - mina
  - minério
  - CFEM
  - royalties
  - barragem
  - drenagem
  - terminal portuário
  - logística
  - produção

keywords_crise:
  - bloqueio
  - bloqueios
  - manifestação
  - protesto
  - greve
  - paralisação
  - ocupação
  - invasão
  - MST
  - Justiça nos Trilhos
  - conflito
  - confronto
  - facções
  - facção
  - crime organizado
  - segurança pública
  - tiroteio
  - ataque

keywords_politico:
  - assembleia
  - câmara
  - vereador
  - deputad
  - lei
  - decreto
  - audiência pública
  - CFEM
  - royalties
  - licenciamento
  - licenças
  - consulta pública

keywords_climatico:
  - chuva
  - chuvas
  - deslizamento
  - alagamento
  - cheia
  - enxurrada
  - temporal
  - vendaval
  - alerta
  - aviso meteorológico
  - INMET

keywords_gerais:
  - VALE
  - mineração
  - Carajás
  - Parauapebas
  - Eldorado do Carajás
  - Canaã dos Carajás
EOF
```

> O front consome `output/dashboard_state.json` com a estrutura exata
> `{ "validatedSources": <número>, "events": [ { "title", "type", "date", "place", "summary",
> "latitude", "longitude" } ] }`. O `type` deve ser sempre um dos quatro valores:
> `Climático`, `Político`, `Operacional` ou `Social / Fiscalização`.

---

## Passo 6 — Servir o dashboard com NGINX

```bash
sudo tee /etc/nginx/sites-available/eixo-norte <<'EOF'
server {
    listen 80;
    server_name _;   # troque por seu domínio, ex.: monitor.exemplo.com.br

    root /opt/eixo-norte;
    index index.html;

    # nunca cachear o JSON/CSV de dados (o front usa fetch sem cache)
    location ~* /output/.*\.(json|csv)$ {
        add_header Cache-Control "no-store, no-cache, must-revalidate";
        try_files $uri =404;
    }

    location / {
        try_files $uri $uri/ /index.html;
    }
}
EOF
```

Habilite e recarregue:

```bash
sudo ln -sf /etc/nginx/sites-available/eixo-norte /etc/nginx/sites-enabled/eixo-norte
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t
sudo systemctl restart nginx
sudo systemctl enable nginx
sudo chmod -R a+rX /opt/eixo-norte
```

Teste no navegador: `http://IP_DA_VM/`

---

## Passo 7 — Automação autônoma com systemd (RECOMENDADO)

### 7.1 — Service (o que rodar)

```bash
sudo tee /etc/systemd/system/eixo-norte.service <<EOF
[Unit]
Description=Pipeline de monitoramento Eixo Norte (Carajás / VALE)
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
User=$USER
WorkingDirectory=/opt/eixo-norte
ExecStart=/opt/eixo-norte/.venv/bin/python /opt/eixo-norte/monitor_daily_dashboard_blocks.py
TimeoutStartSec=600
EOF
```

### 7.2 — Timer (08:00 e 16:00 BRT)

```bash
sudo tee /etc/systemd/system/eixo-norte.timer <<'EOF'
[Unit]
Description=Dispara o pipeline Eixo Norte às 08:00 e 16:00 (BRT)

[Timer]
OnCalendar=*-*-* 08:00:00
OnCalendar=*-*-* 16:00:00
Persistent=true
AccuracySec=1min

[Install]
WantedBy=timers.target
EOF
```

### 7.3 — Ativar

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now eixo-norte.timer
```

### 7.4 — Verificar e testar

```bash
systemctl list-timers eixo-norte.timer       # próximo disparo
sudo systemctl start eixo-norte.service      # rodar AGORA (teste)
journalctl -u eixo-norte.service -n 50 --no-pager
tail -n 50 /opt/eixo-norte/logs/monitor.log
```

A partir daqui o dashboard se atualiza sozinho às 08:00 e 16:00, todos os dias, sem intervenção
manual, e sobrevive a reboots da VM.

> Para registrar a saída do pipeline em `logs/monitor.log`, você pode redirecionar a saída no
> próprio service trocando o `ExecStart` por:
> `ExecStart=/bin/sh -c '/opt/eixo-norte/.venv/bin/python /opt/eixo-norte/monitor_daily_dashboard_blocks.py >> /opt/eixo-norte/logs/monitor.log 2>&1'`

---

## Passo 7 (ALTERNATIVA) — Automação com cron

```bash
crontab -e
```

Adicione (VM já em America/Sao_Paulo → use 08:00 e 16:00 direto):

```cron
# Pipeline Eixo Norte — 08:00 e 16:00 BRT
0 8  * * * cd /opt/eixo-norte && /opt/eixo-norte/.venv/bin/python monitor_daily_dashboard_blocks.py >> /opt/eixo-norte/logs/monitor.log 2>&1
0 16 * * * cd /opt/eixo-norte && /opt/eixo-norte/.venv/bin/python monitor_daily_dashboard_blocks.py >> /opt/eixo-norte/logs/monitor.log 2>&1
```

> Se a VM estiver em UTC, use `0 11 * * *` e `0 19 * * *`. Confira com `crontab -l`.

---

## Passo 8 — (Opcional) Alternativa via Docker

### 8.1 — Instalar Docker

```bash
sudo apt update
sudo apt install -y ca-certificates curl gnupg
sudo install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg | \
  sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg
sudo chmod a+r /etc/apt/keyrings/docker.gpg
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] \
  https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo $VERSION_CODENAME) stable" | \
  sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
sudo apt update
sudo apt install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo usermod -aG docker "$USER"      # depois faça logout/login
```

### 8.2 — Arquivos Docker (em `/opt/eixo-norte`)

`Dockerfile.worker`:

```bash
cat > /opt/eixo-norte/Dockerfile.worker <<'EOF'
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
CMD ["python", "monitor_daily_dashboard_blocks.py"]
EOF
```

`Dockerfile.web`:

```bash
cat > /opt/eixo-norte/Dockerfile.web <<'EOF'
FROM nginx:alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY index.html /usr/share/nginx/html/index.html
EOF
```

`nginx.conf`:

```bash
cat > /opt/eixo-norte/nginx.conf <<'EOF'
server {
    listen 8080;
    root /usr/share/nginx/html;
    index index.html;
    location ~* /output/.*\.(json|csv)$ {
        add_header Cache-Control "no-store, no-cache, must-revalidate";
    }
    location / { try_files $uri $uri/ /index.html; }
}
EOF
```

`docker-compose.yml`:

```bash
cat > /opt/eixo-norte/docker-compose.yml <<'EOF'
services:
  web:
    build:
      context: .
      dockerfile: Dockerfile.web
    ports:
      - "8080:8080"
    volumes:
      - ./output:/usr/share/nginx/html/output:ro
    restart: unless-stopped

  worker:
    build:
      context: .
      dockerfile: Dockerfile.worker
    volumes:
      - ./output:/app/output
      - ./logs:/app/logs
EOF
```

### 8.3 — Subir e agendar

```bash
cd /opt/eixo-norte
docker compose up -d --build web          # frontend em http://IP_DA_VM:8080
docker compose run --rm worker            # gera os dados uma vez (teste)
```

Agende o worker via cron no host (o volume compartilhado faz o `web` enxergar o JSON novo):

```cron
0 8  * * * cd /opt/eixo-norte && /usr/bin/docker compose run --rm worker
0 16 * * * cd /opt/eixo-norte && /usr/bin/docker compose run --rm worker
```

---

## Passo 9 — (Opcional) Firewall e HTTPS

```bash
sudo ufw allow OpenSSH
sudo ufw allow 'Nginx Full'
sudo ufw enable
sudo ufw status
```

HTTPS gratuito com Let's Encrypt (precisa de domínio apontando para a VM):

```bash
sudo apt install -y certbot python3-certbot-nginx
sudo certbot --nginx -d monitor.exemplo.com.br
sudo certbot renew --dry-run
```

---

## Passo 10 — Incorporar no Wix (iframe)

```html
<iframe
  src="https://monitor.exemplo.com.br/"
  style="width:100%; height:100vh; border:0;"
  title="Monitoramento Eixo Norte">
</iframe>
```

---

## Operação e manutenção

| Tarefa | Comando |
|--------|---------|
| Rodar o pipeline agora | `sudo systemctl start eixo-norte.service` |
| Ver próximos disparos | `systemctl list-timers eixo-norte.timer` |
| Ver logs do pipeline | `journalctl -u eixo-norte.service -e` ou `tail -f /opt/eixo-norte/logs/monitor.log` |
| Pausar a automação | `sudo systemctl disable --now eixo-norte.timer` |
| Reativar | `sudo systemctl enable --now eixo-norte.timer` |
| Recarregar NGINX após editar `index.html` | `sudo systemctl reload nginx` |
| Atualizar dependências | `cd /opt/eixo-norte && source .venv/bin/activate && pip install -r requirements.txt` |
| Editar fontes/recorte | editar `sources.yaml` e rodar `sudo systemctl start eixo-norte.service` |

---

## Solução de problemas

- **Dashboard abre com dados de demonstração:** o `index.html` faz fallback para o estado embutido
  quando `output/dashboard_state.json` não existe. Rode `sudo systemctl start eixo-norte.service`
  e confira `ls -la /opt/eixo-norte/output`.
- **404 no `output/dashboard_state.json`:** confirme que o `root` do NGINX é `/opt/eixo-norte` e
  ajuste permissões com `sudo chmod -R a+rX /opt/eixo-norte`.
- **Dados antigos no navegador:** force `Ctrl+F5`. A config do NGINX já manda `no-store`.
- **Nenhum evento coletado:** o INMET e o Portal CR2 mudam o HTML com frequência; os seletores em
  `collect_inmet_avisos` / `collect_portalcr2_eldorado` podem precisar de ajuste. O pipeline
  segue rodando e gerando o estado mesmo se uma fonte falhar (cada coletor está em `try/except`).
- **Instagram sem posts:** as três fontes de Instagram são **stubs** (retornam vazio nesta versão);
  é o comportamento esperado até implementar coleta real via API.
- **Timer não dispara no horário certo:** confira o fuso com `timedatectl` (deve ser
  `America/Sao_Paulo`); se estiver em UTC, ajuste para 11:00 e 19:00.
- **`ModuleNotFoundError` (requests/bs4/yaml):** ative o venv e reinstale
  (`source .venv/bin/activate && pip install -r requirements.txt`).
```
