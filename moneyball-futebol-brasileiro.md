# Projeto: Moneyball do Futebol Brasileiro

> **Instruções para o assistente que receber este documento:**
> Este é o briefing de um projeto que estou começando. Leia tudo antes de responder. Use-o como contexto principal, siga a metodologia e as fases descritas e me ajude a executar, começando pela Fase 1. Responda sempre em português. Antes de escrever código, confirme comigo os pontos da seção **"Decisões em aberto"**.

---

## 1. Contexto

Inspirado no filme/livro *Moneyball* (Billy Beane e o Oakland Athletics, 2002), quero aplicar análise de dados ao futebol brasileiro para **encontrar jogadores subvalorizados nas divisões inferiores**.

O conceito já é usado no exterior: Brentford, Brighton, FC Midtjylland e Liverpool. No Brasil, alguns clubes (Red Bull Bragantino, Athletico-PR, Fortaleza, Botafogo) investem em dados, mas a maioria ainda contrata por indicação e "olho". **As Séries B, C e D quase não são analisadas de forma sistemática**, e é nelas que está a oportunidade.

## 2. Objetivo

Construir um sistema que:

1. **Mapeie os jogadores das Séries B, C e D** do Campeonato Brasileiro.
2. **Compare a eficiência deles com a de jogadores da Série A**, ajustando pela diferença de nível entre as divisões.
3. **Cruze o desempenho projetado com o custo** (valor de mercado, situação contratual) para responder:

> **"Quais jogadores da B, C e D teriam desempenho de titular na Série A e custam uma fração do preço?"**

## 3. O desafio central

Não basta coletar números. **15 gols na Série D não equivalem a 15 gols na Série A.** O núcleo do projeto é uma metodologia justa para comparar jogadores de divisões diferentes.

O futebol também é mais difícil de modelar que o beisebol. O jogo é contínuo e coletivo, e o desempenho individual depende do sistema tático, dos companheiros e da força do time.

## 4. Fontes de dados

| Fonte | Cobertura | O que oferece |
|---|---|---|
| **Sofascore** | A, B, C e parte da D | Estatísticas por jogo (passes, finalizações, desarmes etc.) e nota do jogador |
| **FBref** | A e B | Estatísticas agregadas por temporada |
| **Transfermarkt** | Todas as séries | Idade, posição, valor de mercado, contrato, histórico de clubes e transferências |
| **CBF (súmulas oficiais)** | Todas as séries | Minutos, gols, cartões e escalações: o básico, mas confiável |
| **Ogol / Zerozero** | Todas, incluindo estaduais | Histórico de carreira |
| **StatsBomb Open Data** | Ligas internacionais (amostra) | Útil para estudar e testar métricas avançadas (xG, xT) |

**Limitações importantes:**
- **Quanto mais baixa a divisão, menos dados detalhados.** Na Série D, muitos jogos têm apenas gols, minutos e cartões. O modelo precisa funcionar tanto com dados **ricos** (A, B e C) quanto **pobres** (D).
- **Questão legal:** Sofascore e Transfermarkt não oferecem API oficial e os termos de uso restringem coleta automatizada. Para protótipo pessoal costuma ser tolerado. Para um produto comercial, o caminho é licenciar dados (Footstats, Wyscout, Opta, StatsBomb/Hudl) ou construir base própria a partir de vídeo e súmulas.
- A coleta deve ser respeitosa: cache local, intervalo entre requisições e nada de sobrecarregar servidores.

## 5. Metodologia

### 5.1 Normalização básica
- Converter todas as estatísticas para **valores por 90 minutos**.
- Exigir um **mínimo de minutos jogados** (sugestão inicial: 600 minutos na temporada) para reduzir ruído de amostra pequena.

### 5.2 Comparação por posição
Cada posição é comparada com a mesma posição e tem seu próprio conjunto de métricas. Grupos sugeridos:

| Grupo | Métricas de exemplo |
|---|---|
| Goleiro | Defesas/90, % de defesas, gols sofridos vs. esperados (se houver dado) |
| Zagueiro | Desarmes, interceptações, duelos aéreos ganhos, passes progressivos, % de passe |
| Lateral | Cruzamentos, passes progressivos, conduções progressivas, ações defensivas |
| Volante / meio defensivo | Desarmes + interceptações, recuperações, % de passe, passes progressivos |
| Meia / armador | Passes-chave, xA, passes progressivos, chances criadas |
| Ponta | Dribles certos, xG + xA, conduções progressivas, finalizações |
| Centroavante | Gols sem pênalti/90, xG/90, conversão, finalizações no alvo, duelos aéreos |

Dentro de cada grupo, calcular **percentis** por liga e temporada.

### 5.3 Fator de força da liga (o coração do modelo)
Estimar quanto a produção "vale" em cada divisão:
1. Identificar todos os jogadores que **mudaram de divisão** nas últimas temporadas (D→C, C→B, B→A e também rebaixados).
2. Comparar o desempenho por 90 minutos **antes e depois** da mudança, na mesma posição.
3. Derivar um **fator de conversão** por divisão e por métrica (ex.: "1 gol/90 na Série C ≈ 0,X gol/90 na Série A").
4. Encadear fatores quando necessário (D→C→B→A) e registrar a incerteza, que cresce a cada salto.

### 5.4 Ajuste pela força do time
- Criar um **rating Elo de todos os clubes** usando apenas resultados de partidas, que estão disponíveis para todas as séries.
- Ajustar estatísticas pelo contexto: um destaque num time fraco tende a ter números diferentes de um destaque num time dominante (posse, volume de ações defensivas etc.).

### 5.5 Idade e potencial
- Incluir curvas de idade por posição. Um jogador de 21 anos tem margem de evolução que um de 31 não tem.
- Gerar uma projeção para a temporada atual e outra de 2 a 3 anos.

### 5.6 Projeção e score de eficiência
- **Projeção Série A:** desempenho esperado do jogador se atuasse na Série A, com faixa de incerteza.
- **Score de eficiência:** projeção dividida pelo custo (valor de mercado do Transfermarkt), com bônus para contrato terminando ou jogador livre.
- Saída final: **ranking por posição** com filtros de idade, custo, minutos e divisão.

### 5.7 Para dados escassos (Série D)
- Modelo simplificado baseado em gols, assistências, minutos, titularidade, idade, cartões e força do time (Elo).
- Sinalizar claramente o **nível de confiança** de cada projeção (alto, médio ou baixo), conforme a riqueza dos dados.

## 6. Validação (backtest)

Antes de confiar no modelo, testá-lo no passado:
- Selecionar jogadores que subiram das Séries B e C para a A entre **2022 e 2025**.
- Rodar o modelo apenas com os dados **anteriores** à transferência.
- Verificar se ele teria previsto quem deu certo e quem fracassou (correlação entre projeção e desempenho real, e taxa de acerto no top 20).
- Esse resultado é o principal argumento de credibilidade para apresentar a clubes.

## 7. Fases de execução

### Fase 1 (MVP): Série A vs. Série B
- Coletor de dados para A e B (FBref, Sofascore e Transfermarkt).
- Banco de dados com jogadores, clubes, temporadas, partidas e estatísticas.
- Métricas por 90 minutos, percentis por posição e um primeiro fator de liga entre B e A.
- Primeiro ranking: **"jogadores da Série B com perfil de Série A"**.

### Fase 2: incluir a Série C e validar
- Adicionar a Série C.
- Calcular os fatores de liga C→B→A.
- Rodar o **backtest** (seção 6).

### Fase 3: incluir a Série D
- Coleta a partir de súmulas da CBF e Sofascore, quando houver.
- Modelo simplificado para dados escassos e indicador de confiança.

### Fase 4: painel visual
- Dashboard web com filtros (posição, idade, custo, divisão, minutos).
- Ficha individual com gráfico radar de percentis, histórico, projeção e comparação com jogadores semelhantes da Série A.
- Lista de **jogadores semelhantes** (similaridade por perfil estatístico).

## 8. Stack sugerida

- **Linguagem:** Python
- **Análise:** pandas, numpy, scikit-learn, statsmodels
- **Coleta:** requests, BeautifulSoup e/ou Playwright, com cache local
- **Banco:** SQLite no início, PostgreSQL depois
- **Painel:** Streamlit (rápido para o MVP) ou aplicação web
- **Gráficos:** matplotlib/mplsoccer para radares, plotly para interatividade
- **Organização:** repositório Git com pastas `coleta/`, `dados/`, `modelos/`, `painel/` e `notebooks/`

## 9. Entregáveis esperados

1. Base de dados organizada de jogadores das Séries A, B, C e D.
2. Fatores de força de liga documentados e justificados.
3. Modelo de projeção "desempenho na Série A" com incerteza.
4. Relatório de backtest.
5. Ranking de jogadores subvalorizados por posição.
6. Painel visual navegável.

## 10. Oportunidades de expansão (futuro)

- Categorias de base (sub-20, Copinha).
- Futebol feminino (mercado em crescimento, pouquíssima análise).
- Campeonatos estaduais.
- Ligas sul-americanas de menor visibilidade.
- Serviço de scouting por assinatura para clubes pequenos e médios e para empresários.

## 11. Decisões em aberto (perguntar antes de começar)

1. **Nível de programação:** eu programo? O código deve vir comentado e explicado passo a passo ou mais pronto?
2. **Objetivo final:** projeto pessoal/portfólio ou produto comercial para clubes e empresários? Isso define a estratégia de dados (coleta própria vs. licenciamento).
3. **Temporadas:** quantas temporadas históricas usar (sugestão: 2021 a 2025)?
4. **Ambiente:** onde vou rodar o código (meu computador, Google Colab, servidor)?
5. **Prioridade de posição:** começar por todas ou por uma posição específica (ex.: centroavantes) para validar a ideia mais rápido?

---

**Próximo passo:** confirmar as decisões em aberto e iniciar a **Fase 1** com o coletor de dados das Séries A e B, as métricas por 90 minutos e o primeiro ranking.
