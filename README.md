# Scout: Moneyball do Futebol Brasileiro

Robô que procura **jogadores da Série B com desempenho de titular da Série A** e cruza isso
com o custo (valor de mercado e contrato). O briefing completo está em
[moneyball-futebol-brasileiro.md](moneyball-futebol-brasileiro.md).

**Status: Fase 1 (MVP Série A × Série B, temporadas 2018 a 2026).**

## Onde ver os resultados

**Página:** `https://matheusbruno7.github.io/scout/` (gráfico, ranking com filtros e ficha de cada jogador).
Ela é republicada a cada execução do robô.

### Ativar (uma vez só)

1. No repositório: **Settings → Pages → Build and deployment → Source: GitHub Actions**.
2. Aba **Actions** → **Robô Scout** → **Run workflow**. A primeira execução demora de 1h30 a 3h.
3. Quando terminar, a página está no endereço acima.

No plano gratuito do GitHub, a página (GitHub Pages) só funciona com o repositório **público**.

Os mesmos números também ficam na pasta [`resultados/`](resultados/):

| Arquivo | O que é |
|---|---|
| `RANKING.md` | Leitura rápida: top 25 geral e top 10 por posição da temporada mais recente |
| `ranking_serie_b_<ano>.csv` | Ranking completo de cada temporada (abre no Excel) |
| `fatores_liga.md` | Quanto a produção na B "vale" na A, métrica por métrica, com a margem de erro |

## Como o robô funciona

O robô roda no **GitHub Actions** (servidores do GitHub, de graça para repositórios públicos):

1. **Toda segunda às 06:00 (Brasília)**, ou quando você clica em *Run workflow*.
2. Recupera o banco de dados da execução anterior (fica guardado na Release `base-de-dados`).
3. Baixa só o que é novo: jogos encerrados desde a última vez e os elencos da temporada atual.
4. Recalcula métricas, fatores de liga e o ranking.
5. Guarda o banco de volta na Release e publica a pasta `resultados/`.

A **primeira execução** baixa 2018 a 2026 inteiro (cerca de 6.800 jogos) e leva de 1h30 a 3h.
Se o tempo acabar, ela salva o que conseguiu e a próxima continua de onde parou.

### Rodar agora (sem esperar segunda-feira)

Aba **Actions** → **Robô Scout** → **Run workflow** → **Run workflow**.

## Fontes de dados

| Fonte | Uso | Observação |
|---|---|---|
| ESPN (API pública do site) | Jogos, escalações, minutos, gols, assistências, finalizações, faltas, cartões, defesas, linha do tempo dos gols | Séries A e B desde 2018 |
| Transfermarkt | Posição detalhada, nascimento, valor de mercado, contrato | Sem API oficial; coleta lenta (3 s entre páginas), uso pessoal |
| Sofascore, FBref | **Não usados** | Bloqueiam acesso automatizado (403 / anti-robô). O robô não contorna bloqueios. |

Consequência: na Fase 1 não há passes, desarmes nem xG. As métricas usadas por posição estão em
[`modelos/posicoes.py`](modelos/posicoes.py). Para dados ricos o caminho é licenciar (Footstats, Wyscout, Opta).

## Metodologia (resumo)

- **Por 90 minutos**, mínimo de 600 minutos para entrar no ranking.
- **Amostra pequena puxada para a média** (quem jogou pouco não vira craque por 3 jogos bons).
- **Saldo on/off**: saldo de gols do time com o jogador em campo menos o saldo sem ele. Mede impacto
  coletivo e já desconta a força do próprio time.
- **Fator de liga B → A**: compara o mesmo jogador antes e depois de subir (e de cair), nas duas
  direções, para cancelar o viés de quem sobe em alta. Margem de erro por reamostragem.
- **Elo** de todos os clubes (A e B na mesma escala), mostrado como contexto.
- **% vs titulares A**: onde o desempenho projetado ficaria entre os titulares da A na mesma posição
  (50 = titular mediano).
- **Custo-benefício**: % vs titulares ÷ raiz(valor em mi € + 0,1), +15% com contrato acabando em 12 meses.

## Estrutura

```
coleta/      coletores (ESPN, Transfermarkt) e vínculo entre as fontes
dados/       banco SQLite (o arquivo .db não vai para o Git)
modelos/     métricas, Elo, fator de liga, ranking e relatórios
painel/      Fase 4
notebooks/   análises exploratórias / backtest
resultados/  saídas publicadas pelo robô
rodar.py     ponto de entrada
config.py    parâmetros (temporadas, mínimos de minutos, intervalos de coleta)
```

## Rodar no próprio computador (opcional)

```
pip install -r requirements.txt
python rodar.py tudo --temporadas 2024-2025
```

## Próximas fases

- **Fase 2**: Série C, fatores C → B → A e backtest 2022–2025.
- **Fase 3**: Série D com modelo para dados escassos e indicador de confiança.
- **Fase 4**: painel visual com filtros, radar e jogadores semelhantes.
