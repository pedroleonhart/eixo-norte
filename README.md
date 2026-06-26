# Dashboard Eixo Norte (VALE / Carajás)

Monitoramento diário da Região dos Carajás / Sudeste do Pará (mineração, VALE, EFC, clima,
política local e crises). O pipeline Python coleta as fontes, classifica e gera
`output/dashboard_state.json`, consumido dinamicamente pelo `index.html`.

## Conteúdo do pacote

```
eixo-norte/
├── index.html                          ← dashboard (frontend, carrega o JSON dinamicamente)
├── monitor_daily_dashboard_blocks.py   ← pipeline de coleta/consolidação
├── requirements.txt                    ← dependências Python
├── sources.yaml                        ← fontes + recorte territorial (Carajás)
├── keywords.yaml                       ← regras de classificação
├── install.sh                          ← instalador autônomo (1 comando) para VM Ubuntu
├── nginx-eixo-norte.conf               ← config NGINX para deploy no host
├── nginx.conf                          ← config NGINX usada no container web (Docker)
├── Dockerfile.web / Dockerfile.worker  ← imagens Docker
├── docker-compose.yml                  ← orquestração Docker (web + worker)
├── systemd/
│   ├── eixo-norte.service              ← unit do pipeline
│   └── eixo-norte.timer                ← agendamento 08:00 e 16:00 BRT
├── output/
│   └── dashboard_state.json            ← estado inicial (semente); regenerado pelo pipeline
└── logs/                               ← logs das execuções
```

## Instalação rápida (VM Ubuntu, 1 comando)

Extraia o zip na VM e rode:

```bash
cd eixo-norte
sudo bash install.sh
```

O script instala dependências, ajusta o fuso para `America/Sao_Paulo`, copia tudo para
`/opt/eixo-norte`, cria o virtualenv, roda o pipeline, configura o NGINX (porta 80) e instala
o service + timer do systemd (08:00 e 16:00 BRT). Ao final, acesse `http://<IP_DA_VM>/`.

## Instalação manual

Veja o guia completo passo a passo em `SETUP-VM-UBUNTU-EIXO-NORTE.md` (entregue junto).

## Fontes monitoradas

| Fonte | ID | Tipo |
|-------|-----|------|
| INMET - Avisos | `inmet_avisos` | Climático |
| Portal CR2 - Leis Eldorado | `portalcr2_eldorado_leis` | Político-institucional |
| Repórter Brasil - Mineração | `reporter_brasil_mineracao` | Mídia / Crise |
| INFOPEBAS / Metabase Carajás / Câmara de Parauapebas (Instagram) | `ig_*` | Stubs (a implementar) |

Recorte territorial: Parauapebas, Ourilândia do Norte, Curionópolis, Canaã dos Carajás,
Eldorado do Carajás e Marabá (PA). Categorias de evento: `Climático`, `Político`,
`Operacional`, `Social / Fiscalização`. Janela padrão: 30 dias.

## Formato do `dashboard_state.json`

```json
{
  "validatedSources": 6,
  "events": [
    {
      "title": "INMET · aviso de chuvas intensas",
      "type": "Climático",
      "date": "19 mai 2026",
      "place": "Parauapebas, PA",
      "summary": "Aviso meteorológico com potencial impacto operacional.",
      "latitude": -6.0678,
      "longitude": -49.9022
    }
  ]
}
```

## Operação

| Tarefa | Comando |
|--------|---------|
| Rodar o pipeline agora | `sudo systemctl start eixo-norte.service` |
| Ver próximos disparos | `systemctl list-timers eixo-norte.timer` |
| Ver logs | `tail -f /opt/eixo-norte/logs/monitor.log` |
| Pausar automação | `sudo systemctl disable --now eixo-norte.timer` |
| Editar fontes/recorte | editar `sources.yaml` e `sudo systemctl start eixo-norte.service` |

## Docker (alternativa)

```bash
docker compose up -d --build web      # frontend em http://<IP>:8080
docker compose run --rm worker        # gera os dados
```

Agende o worker via cron no host (08:00 e 16:00).

## Notas

- Os perfis de Instagram são **stubs** (retornam vazio) até implementar coleta real via API.
- Os seletores HTML do INMET e Portal CR2 podem precisar de ajuste conforme o site muda; cada
  coletor roda em `try/except`, então uma fonte com falha não derruba o pipeline.
- O `index.html` faz fallback para o estado embutido de demonstração caso o JSON não exista.
