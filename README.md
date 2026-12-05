# Fiscalize Smart City ETL

Pipeline de dados em Python que coleta clima e qualidade do ar de quatro cidades da Região
Metropolitana do Recife na API pública [Open-Meteo](https://open-meteo.com/), guarda o dado bruto
no MongoDB Atlas, trata com pandas e grava o resultado no NeonDB (PostgreSQL), com orquestração e
agendamento pelo Prefect.

Os dados tratados alimentam três produtos: um dashboard em Streamlit, um servidor MCP com
perguntas em português e o Painel Ambiental do aplicativo
[Fiscalize](https://github.com/ArthurLins00/Projetos-V).

## Sumário

- [Arquitetura](#arquitetura)
- [API utilizada](#api-utilizada)
- [Etapas da pipeline](#etapas-da-pipeline)
- [Bancos de dados](#bancos-de-dados)
- [Frameworks e bibliotecas](#frameworks-e-bibliotecas)
- [Estrutura do repositório](#estrutura-do-repositório)
- [Como executar](#como-executar)
- [Produtos da pipeline](#produtos-da-pipeline)

## Arquitetura

```mermaid
flowchart LR
    API[Open-Meteo<br/>3 endpoints] -->|extract| MONGO[(MongoDB Atlas<br/>dado bruto)]
    MONGO -->|busca| T[Transform<br/>pandas]
    T -->|load| NEON[(NeonDB<br/>dado tratado)]
    NEON --> DASH[Dashboard<br/>Streamlit]
    NEON --> MCP[Servidor MCP<br/>FastMCP]
    NEON --> APP[App Fiscalize<br/>Painel Ambiental]
    MCP --> DASH
    PREFECT[Prefect] -.orquestra e agenda.-> API
```

## API utilizada

A [Open-Meteo](https://open-meteo.com/en/docs) é pública e não exige chave. A pipeline consome três
endpoints:

| Dado | Endpoint | Variáveis coletadas |
|---|---|---|
| Clima atual | `https://api.open-meteo.com/v1/forecast` | `temperature_2m`, `relative_humidity_2m`, `precipitation`, `wind_speed_10m`, `weather_code` |
| Qualidade do ar atual | `https://air-quality-api.open-meteo.com/v1/air-quality` | `pm10`, `pm2_5`, `ozone`, `us_aqi` |
| Histórico dos últimos 7 dias | `https://archive-api.open-meteo.com/v1/archive` | `temperature_2m_max`, `temperature_2m_min`, `precipitation_sum` |

A API recebe latitude e longitude. Os nomes das cidades são usados apenas dentro do projeto e
convertidos em coordenadas pelo dicionário `CIDADES_VALIDAS`:

| Cidade | Latitude | Longitude |
|---|---|---|
| `recife` | -8.0578 | -34.8829 |
| `olinda` | -8.0089 | -34.8553 |
| `jaboatao_dos_guararapes` | -8.1130 | -35.0150 |
| `paulista` | -7.9407 | -34.8730 |

## Etapas da pipeline

O flow `pipeline-fiscalize-smartcity` ([src/flow.py](src/flow.py)) recebe uma cidade e repete a
sequência abaixo para clima atual, qualidade do ar e histórico.

### 1. Extração

A classe `OpenMeteoExtractor` ([src/extract.py](src/extract.py)) valida a cidade, resolve as
coordenadas e faz a requisição HTTP com tempo limite de 15 segundos e fuso `America/Recife`.

### 2. Carga bruta

`Load.load_mongo` ([src/load.py](src/load.py)) grava no MongoDB Atlas a resposta da API sem
alterações, dentro de um documento com os metadados da coleta:

```json
{
  "cidade": "recife",
  "tipo": "clima_atual",
  "coletado_em": "data e hora em UTC",
  "dado_bruto": { "resposta original da API": "..." }
}
```

Guardar o original permite reprocessar os dados sem consultar a API novamente.

### 3. Transformação

`Load.buscar_mongo` recupera os documentos da cidade e a classe `Transform`
([src/transform.py](src/transform.py)) os converte em `DataFrame`s:

- seleciona os campos relevantes do JSON e renomeia as colunas para português, com a unidade no nome;
- no histórico, desmembra as listas diárias da API em uma linha por cidade e por dia.

### 4. Carga tratada

`Load.load_neon` grava cada `DataFrame` no NeonDB. Na primeira execução a tabela é criada com chave
primária composta. A gravação usa `ON CONFLICT DO NOTHING`, então executar a pipeline várias vezes
não duplica linhas: quando a chave já existe, o primeiro valor gravado é mantido.

### Orquestração, resiliência e agendamento

Cada passo é uma task do Prefect, com repetição automática em caso de falha:

| Tasks | Novas tentativas | Intervalo |
|---|---|---|
| Extração na API | 3 | 5 s |
| Gravação e leitura no MongoDB | 2 | 5 s |
| Carga no NeonDB | 2 | 5 s |

[agendar.py](agendar.py) cria um deployment por cidade, executado todos os dias às 08h (horário do
Recife). Como cada cidade é um deployment separado, a falha de uma não afeta as outras.

## Bancos de dados

### MongoDB Atlas (NoSQL, dado bruto)

Banco `fiscalize_smartcity` (configurável por `MONGODB_DB_NOME`), com uma coleção por tipo de dado:
`clima_atual_raw`, `qualidade_ar_raw` e `historico_clima_raw`.

### NeonDB (PostgreSQL, dado tratado)

| Tabela | Chave primária | Demais colunas |
|---|---|---|
| `clima_atual` | `cidade`, `coletado_em` | `temperatura_c`, `umidade_relativa_pct`, `precipitacao_mm`, `vento_kmh`, `codigo_tempo` |
| `qualidade_ar` | `cidade`, `coletado_em` | `pm10`, `pm2_5`, `ozonio`, `indice_us_aqi` |
| `historico_clima` | `cidade`, `data` | `temperatura_max_c`, `temperatura_min_c`, `precipitacao_total_mm` |

O documento bruto fica no MongoDB porque o formato JSON da API é guardado como veio. O dado tratado
fica no PostgreSQL porque tem colunas fixas, chaves e é consultado com SQL pelos produtos.

## Frameworks e bibliotecas

| Ferramenta | Uso no projeto |
|---|---|
| Python | Linguagem da pipeline, organizada em classes |
| requests | Chamadas à API Open-Meteo |
| pymongo | Acesso ao MongoDB Atlas |
| pandas | Transformação dos dados |
| SQLAlchemy e psycopg2 | Acesso ao NeonDB |
| Prefect | Orquestração, repetição em falhas e agendamento |
| python-dotenv | Leitura das variáveis do arquivo `.env` |
| Streamlit e Plotly | Dashboard e gráficos |
| FastMCP | Servidor e cliente MCP |
| openai | Chamadas ao modelo de linguagem usado pelo servidor MCP |
| pytest | Testes do validador de SQL |

## Estrutura do repositório

```
.
├── src/
│   ├── extract.py        extração na Open-Meteo
│   ├── transform.py      transformação com pandas
│   ├── load.py           carga no MongoDB Atlas e no NeonDB
│   ├── flow.py           flow do Prefect (orquestração principal)
│   └── pipeline.py       execução sequencial sem Prefect
├── mcp_server/
│   ├── servidor.py       ferramentas MCP
│   ├── cliente_mcp.py    cliente MCP usado pelo dashboard
│   ├── banco.py          acesso somente leitura ao NeonDB e validação do SQL
│   ├── assistente.py     chamadas ao modelo de linguagem
│   ├── cliente_teste.py  teste do servidor pelo terminal
│   └── test_banco.py     testes automatizados
├── agendar.py            agendamento diário das quatro cidades
├── dashboard.py          dashboard em Streamlit
├── requirements.txt
└── .env.example          modelo do arquivo .env
```

## Como executar

### Pré-requisitos

- Python 3.12
- Um cluster no [MongoDB Atlas](https://www.mongodb.com/atlas)
- Um banco no [Neon](https://neon.tech/)
- Opcional: chave de uma API de modelo de linguagem compatível com a biblioteca `openai`, usada
  somente nas perguntas em português do servidor MCP

### 1. Instalação

Os comandos usam o PowerShell, na raiz do projeto.

```powershell
git clone https://github.com/ArthurLima05/fiscalize-etl-smartcity.git
cd fiscalize-etl-smartcity
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt -r mcp_server/requirements.txt
```

No Linux ou macOS, ative o ambiente com `source .venv/bin/activate`.

### 2. Variáveis de ambiente

```powershell
copy .env.example .env
```

| Variável | Obrigatória | Descrição |
|---|---|---|
| `MONGODB_URI` | Sim | String de conexão do MongoDB Atlas |
| `NEON_DATABASE_URL` | Sim | String de conexão do NeonDB |
| `MONGODB_DB_NOME` | Não | Nome do banco no MongoDB (padrão `fiscalize_smartcity`) |
| `GPT` | Só para perguntas em português | Chave da API do modelo de linguagem |
| `MODELO` | Não | Modelo usado (padrão `gpt-6-luna`) |
| `BASE_URL` | Não | Endereço de outro serviço compatível |

O arquivo `.env` contém senhas e chaves. Ele está no `.gitignore` e não deve ser enviado ao GitHub.

### 3. Executar a pipeline uma vez

```powershell
python -m src.flow recife
```

Para executar sem o Prefect: `python -m src.pipeline recife`.

### 4. Executar com agendamento

São necessários dois terminais, ambos na raiz do projeto e com o ambiente virtual ativado.

Terminal 1, servidor do Prefect:

```powershell
$env:PREFECT_API_URL="http://127.0.0.1:4200/api"; python -m prefect server start
```

Terminal 2, depois que o servidor iniciar:

```powershell
$env:PREFECT_API_URL="http://127.0.0.1:4200/api"; python agendar.py
```

As execuções aparecem em http://127.0.0.1:4200. O agendamento só funciona enquanto os dois terminais
estiverem abertos. Para usar outro horário, informe um cron, por exemplo
`python agendar.py "0 */6 * * *"` (a cada 6 horas).

### 5. Dashboard

```powershell
streamlit run dashboard.py
```

Execute a pipeline antes, para que as tabelas existam.

### 6. Servidor MCP e testes

```powershell
python mcp_server/cliente_teste.py "Qual cidade teve mais chuva nos últimos 7 dias?"
python -m pytest mcp_server
```

O primeiro comando lista as ferramentas e tabelas e responde à pergunta. Para conectar um cliente
MCP externo, configure-o para iniciar `mcp_server/servidor.py` (transporte stdio).

## Produtos da pipeline

### Dashboard

[dashboard.py](dashboard.py) lê o NeonDB e mostra, por cidade, as condições atuais, o histórico de
7 dias, o comparativo entre cidades, a avaliação de risco (chuva acumulada e qualidade do ar) e uma
área para explorar o servidor MCP.

### Servidor MCP

O [MCP](https://modelcontextprotocol.io/) é um protocolo aberto que permite a um modelo de linguagem
usar ferramentas externas. O servidor deste repositório expõe o NeonDB:

| Ferramenta | Descrição |
|---|---|
| `listar_tabelas` | Lista as tabelas do banco |
| `descrever_tabela` | Mostra colunas e tipos de uma tabela |
| `contar_linhas` | Conta as linhas de uma tabela |
| `executar_select` | Executa um único `SELECT` |
| `perguntar_ao_banco` | Responde a uma pergunta em português |

```
pergunta -> modelo gera o SQL -> validação -> NeonDB -> modelo explica o resultado
```

Proteções: só é aceita uma instrução `SELECT` ou `WITH`, a conexão é somente leitura, há tempo
limite de 10 segundos, são retornadas no máximo 10 linhas e, se o SQL gerado falhar, há uma única
nova tentativa.

O dashboard é cliente deste servidor: `ClienteMCP` o inicia por stdio e mantém a conexão aberta. Na
primeira abertura o carregamento pode levar algumas dezenas de segundos.

### Painel Ambiental no aplicativo Fiscalize

O código está no repositório do aplicativo:
[github.com/ArthurLins00/Projetos-V](https://github.com/ArthurLins00/Projetos-V). O gestor público
acompanha as condições das cidades e tem acesso a:

- **Chuva × Chamados:** cruza a chuva dos últimos 7 dias com os chamados de Infraestrutura,
  Saneamento Básico e Água e Esgoto e define a prioridade de atendimento por cidade. É uma regra de
  priorização, e não uma prova de que a chuva causou os chamados.
- **Pergunte sobre os dados:** um assistente que usa o servidor MCP `fiscalize-ambiental`, com seis
  ferramentas somente de leitura (`listar_cidades`, `condicoes_atuais`, `historico_cidade`,
  `ranking_cidades`, `alertas_ativos` e `chamados_x_chuva`). O modelo escolhe a ferramenta e não
  escreve SQL.
