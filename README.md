# 🎫 Jira Ticket Monitor

Monitor de tickets do Jira que fica na **menu bar do macOS**. Mostra quantos tickets você tem atribuídos e alerta sobre SLAs próximos de vencer.

---

## 🎯 Objetivo

Permitir que analistas de suporte/TI acompanhem seus tickets do Jira de forma visual e não-intrusiva, diretamente na barra de menus do macOS, com alertas visuais de SLA.

---

## ✨ Funcionalidades

| Feature | Descrição |
|---------|-----------|
| **Ícone na Menu Bar** | 🎫 + contador de tickets + indicador de SLA |
| **Indicadores de SLA** | 🟢 OK · 🟡 Próximo de vencer · 🔴 Vencido |
| **Lista de Tickets** | Dropdown com todos os tickets ordenados por urgência |
| **Clique para Abrir** | Abre o ticket no browser |
| **Atualização Automática** | Refresh a cada 60 segundos |
| **Configurações Editáveis** | Email, API Token, JQL direto pelo app |
| **Auto-Start** | Opção de iniciar com o macOS |
| **Sem Dock** | Roda invisível, só na menu bar |

---

## 📦 Instalação

### Para Usuários (via DMG)

1. Baixe o arquivo `Jira Ticket Monitor-v1.0.0.dmg`
2. Abra o DMG
3. Arraste o app para a pasta **Applications**
4. Abra o app (primeira vez: clique direito → Abrir)
5. Preencha seus dados no wizard de configuração
6. Pronto! O 🎫 aparece na menu bar

### Requisitos

- **macOS** 10.13 ou superior
- **Python 3** (o app oferece opções de instalação se não tiver)

---

## 🔧 Como Funciona

### Arquitetura

```
┌─────────────────────────────────────────────────────────────┐
│                         macOS                                │
│  ┌─────────────────────────────────────────────────────────┐│
│  │  Menu Bar                              🎫 3 🟡          ││
│  └─────────────────────────────────────────────────────────┘│
│                              │                               │
│                              ▼                               │
│  ┌─────────────────────────────────────────────────────────┐│
│  │  Jira Ticket Monitor.app                                 ││
│  │  ┌─────────────┐  ┌─────────────┐  ┌─────────────────┐  ││
│  │  │  monitor.py │──│  Jira API   │──│  Menu Dropdown  │  ││
│  │  │             │  │             │  │                 │  ││
│  │  │  - Timer    │  │  - Auth     │  │  - Tickets      │  ││
│  │  │  - Refresh  │  │  - JQL      │  │  - Config       │  ││
│  │  │  - SLA calc │  │  - Fields   │  │  - Actions      │  ││
│  │  └─────────────┘  └─────────────┘  └─────────────────┘  ││
│  └─────────────────────────────────────────────────────────┘│
│                              │                               │
│                              ▼                               │
│  ┌─────────────────────────────────────────────────────────┐│
│  │  ~/Library/Application Support/JiraTicketMonitor/       ││
│  │  ├── config.json    (configurações do usuário)          ││
│  │  ├── monitor.log    (logs de operação)                  ││
│  │  ├── install.log    (logs de instalação)                ││
│  │  └── venv/          (ambiente Python isolado)           ││
│  └─────────────────────────────────────────────────────────┘│
└─────────────────────────────────────────────────────────────┘
```

### Fluxo de Primeira Execução

```
1. Usuário abre o app
         │
         ▼
2. Python 3 instalado?
         │
    ┌────┴────┐
    Não      Sim
    │         │
    ▼         ▼
3. Mostra    4. Cria venv em
   opções       ~/Library/Application Support/
   instalação   JiraTicketMonitor/venv/
    │         │
    ▼         ▼
   Exit    5. Instala dependências
              (rumps, requests, pyobjc)
              │
              ▼
           6. Config existe?
              │
         ┌────┴────┐
         Não      Sim
         │         │
         ▼         ▼
      7. Wizard  8. Inicia
         config     monitor
         │         │
         ▼         │
      Salva       │
      config      │
         │        │
         └────────┘
              │
              ▼
           9. 🎫 aparece na menu bar
```

### Indicadores de SLA

| Ícone | Status | Condição |
|-------|--------|----------|
| 🟢 | OK | Tempo restante > 30 minutos **OU** ticket já respondido |
| 🟡 | Atenção | Tempo restante ≤ 30 minutos |
| 🔴 | Vencido | SLA em andamento já passou |

> **Nota:** Apenas SLAs **em andamento** são considerados. Tickets já respondidos ficam 🟢 mesmo que o SLA inicial tenha vencido, permitindo foco nos tickets que realmente precisam de atenção.

### Campos de SLA Monitorados

- `customfield_10123` - Time to resolution
- `customfield_10124` - Time to first response  
- `customfield_18752` - Time to Resolution (TTR)
- `customfield_12878` - In Progress - Waiting for support

---

## 📁 Estrutura do Projeto

```
jira-ticket-monitor/
├── monitor.py          # Código principal do app
├── build-app.sh        # Script para gerar o .app bundle
├── requirements.txt    # Dependências Python
├── README.md           # Esta documentação
└── dist/               # Arquivos de distribuição
    ├── Jira Ticket Monitor.app
    └── Jira Ticket Monitor-v1.0.0.dmg
```

---

## 🔨 Para Desenvolvedores

### Gerar novo build

```bash
./build-app.sh
```

Isso cria:
- `dist/Jira Ticket Monitor.app` - App bundle
- `dist/Jira Ticket Monitor-v1.0.0.dmg` - DMG para distribuição

### Atualizar o app instalado

Após fazer alterações no código e gerar um novo build:

```bash
# 1. Feche o app (clique no ícone 🎫 → Sair)

# 2. Gere o novo build
./build-app.sh

# 3. Copie para Applications (substitui o antigo)
cp -R dist/"Jira Ticket Monitor.app" /Applications/

# 4. Abra o app atualizado
open /Applications/"Jira Ticket Monitor.app"
```

**Alternativa via DMG:**
1. Abra o DMG: `open dist/Jira\ Ticket\ Monitor-v1.0.0.dmg`
2. Arraste para Applications (substituir quando perguntado)

### Rodar localmente (dev)

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python monitor.py
```

### Logs

```bash
# Log de operação
tail -f ~/Library/Application\ Support/JiraTicketMonitor/monitor.log

# Log de instalação
cat ~/Library/Application\ Support/JiraTicketMonitor/install.log
```

---

## ⚙️ Configuração

A configuração é salva em:
```
~/Library/Application Support/JiraTicketMonitor/config.json
```

### Campos

```json
{
  "jira_url": "https://empresa.atlassian.net/",
  "username": "seu.email@empresa.com",
  "api_token": "seu-token-aqui",
  "project_key": "IT",
  "refresh_interval": 60,
  "jql_query": "project = IT AND assignee = currentUser() AND status IN (...)"
}
```

### Editar pelo App

Menu → ⚙️ Configurações:
- Editar Email
- Editar API Token
- Editar URL do Jira
- Editar JQL
- Toggle Auto-start
- Testar Conexão

---

## 🔑 Como Gerar API Token

1. Acesse: https://id.atlassian.com/manage/api-tokens
2. Clique em **"Create API token"**
3. Dê um nome (ex: "Jira Monitor")
4. Copie o token gerado
5. Cole no wizard do app

---

## 🐛 Troubleshooting

### App não abre
- Clique direito → Abrir (primeira vez)
- Verifique se tem Python 3: `python3 --version`

### Nenhum ticket aparece
- Verifique a JQL em ⚙️ Configurações
- Teste a conexão em ⚙️ → Testar Conexão
- Verifique o log: `tail ~/Library/Application\ Support/JiraTicketMonitor/monitor.log`

### Erro de autenticação
- Regenere o API Token
- Atualize em ⚙️ → Editar API Token

---

## 📄 Licença

MIT License - Uso livre

---

## 👤 Autor

Desenvolvido com ❤️ para produtividade
