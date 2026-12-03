"""
Configurações centrais do projeto Scout (Moneyball do Futebol Brasileiro).

Tudo que você talvez queira ajustar sem mexer no resto do código está aqui.
"""
from pathlib import Path

# Pasta raiz do projeto (onde este arquivo está)
RAIZ = Path(__file__).resolve().parent

# Banco de dados SQLite e cache de páginas baixadas
PASTA_DADOS = RAIZ / "dados"
CAMINHO_BANCO = PASTA_DADOS / "scout.db"
PASTA_CACHE = PASTA_DADOS / "cache"

# Onde o robô grava os rankings e relatórios (essa pasta vai para o GitHub)
PASTA_RESULTADOS = RAIZ / "resultados"

# Temporadas analisadas (o Brasileirão é ano-calendário)
TEMPORADAS = list(range(2018, 2027))  # 2018 a 2026

# Ligas da Fase 1 e seus códigos em cada fonte
LIGAS = {
    "A": {
        "espn": "bra.1",
        "tm_codigo": "BRA1",
        "tm_slug": "campeonato-brasileiro-serie-a",
    },
    "B": {
        "espn": "bra.2",
        "tm_codigo": "BRA2",
        "tm_slug": "campeonato-brasileiro-serie-b",
    },
}

# No Transfermarkt, a temporada 2025 do Brasileirão é "saison_id=2024".
def tm_saison_id(temporada: int) -> int:
    return temporada - 1


# ---------- Coleta respeitosa ----------
# Intervalo mínimo (segundos) entre requisições ao mesmo site
INTERVALO_SEGUNDOS = {
    "site.api.espn.com": 0.4,
    "site.web.api.espn.com": 0.4,
    "www.transfermarkt.com.br": 3.0,
}
INTERVALO_PADRAO = 2.0
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)

# ---------- Metodologia ----------
MIN_MINUTOS = 600            # mínimo para entrar no ranking (seção 5.1)
MIN_MINUTOS_FATOR = 450      # mínimo em cada lado para entrar no cálculo do fator de liga
MIN_MINUTOS_REFERENCIA_A = 900   # jogadores da Série A usados como régua
MIN_MINUTOS_TITULAR_A = 1500     # "titular de Série A" para o corte de perfil
ENCOLHIMENTO_MINUTOS = 900   # quanto puxar amostras pequenas para a média (ver modelos/metricas.py)
SORTEIOS_INCERTEZA = 300     # reamostragens (bootstrap) para a faixa de incerteza
