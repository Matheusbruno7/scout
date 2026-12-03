"""
Banco de dados SQLite do projeto.

Tabelas de COLETA (preenchidas pelos coletores):
  clubes_espn      - clubes como aparecem na ESPN
  partidas         - uma linha por jogo (liga, temporada, placar)
  atuacoes         - uma linha por jogador por jogo (minutos, gols, finalizações...)
  jogadores_espn   - cadastro do jogador na ESPN (+ vínculo com o Transfermarkt)
  tm_clubes        - clubes de cada liga/temporada no Transfermarkt
  tm_elenco        - elenco de cada clube/temporada no Transfermarkt (posição, valor, contrato)
  mapa_clubes      - qual clube da ESPN é qual clube do Transfermarkt em cada temporada

Tabelas de MODELO (recriadas a cada execução do modelo):
  metricas_temporada, fatores_liga, elo_clubes, ranking
"""
import sqlite3
from contextlib import contextmanager

from config import CAMINHO_BANCO

ESQUEMA = """
CREATE TABLE IF NOT EXISTS clubes_espn (
    espn_team_id   TEXT PRIMARY KEY,
    nome           TEXT
);

CREATE TABLE IF NOT EXISTS partidas (
    event_id       TEXT PRIMARY KEY,
    liga           TEXT NOT NULL,
    temporada      INTEGER NOT NULL,
    data           TEXT,
    mandante_id    TEXT,
    visitante_id   TEXT,
    gols_mandante  INTEGER,
    gols_visitante INTEGER,
    detalhada      INTEGER DEFAULT 0   -- 1 quando já baixamos as atuações dos jogadores
);

CREATE TABLE IF NOT EXISTS atuacoes (
    event_id          TEXT NOT NULL,
    espn_player_id    TEXT NOT NULL,
    espn_team_id      TEXT NOT NULL,
    posicao_espn      TEXT,
    titular           INTEGER,
    min_entrada       REAL,
    min_saida         REAL,
    minutos           REAL,
    gols              INTEGER,
    gols_penalti      INTEGER,
    gols_contra       INTEGER,
    assistencias      INTEGER,
    finalizacoes      INTEGER,
    no_alvo           INTEGER,
    faltas_cometidas  INTEGER,
    faltas_sofridas   INTEGER,
    amarelos          INTEGER,
    vermelhos         INTEGER,
    impedimentos      INTEGER,
    defesas           INTEGER,
    gols_sofridos_gk  INTEGER,
    chutes_enfrentados INTEGER,
    gols_pro_em_campo   INTEGER,  -- gols do time enquanto o jogador estava em campo
    gols_contra_em_campo INTEGER, -- gols sofridos pelo time enquanto ele estava em campo
    PRIMARY KEY (event_id, espn_player_id)
);

CREATE TABLE IF NOT EXISTS jogadores_espn (
    espn_player_id TEXT PRIMARY KEY,
    nome           TEXT,
    nome_completo  TEXT,
    nascimento     TEXT,           -- AAAA-MM-DD (quando conhecido)
    tm_player_id   TEXT,           -- vínculo com o Transfermarkt
    vinculo_metodo TEXT,           -- como o vínculo foi feito (nome, nascimento...)
    dob_consultado INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS tm_clubes (
    tm_club_id  TEXT NOT NULL,
    temporada   INTEGER NOT NULL,
    liga        TEXT NOT NULL,
    nome        TEXT,
    slug        TEXT,
    elenco_ok   INTEGER DEFAULT 0,
    PRIMARY KEY (tm_club_id, temporada)
);

CREATE TABLE IF NOT EXISTS tm_elenco (
    tm_player_id  TEXT NOT NULL,
    tm_club_id    TEXT NOT NULL,
    temporada     INTEGER NOT NULL,
    nome          TEXT,
    posicao       TEXT,
    nascimento    TEXT,
    altura_cm     INTEGER,
    pe            TEXT,
    valor_eur     REAL,
    contrato_ate  TEXT,
    PRIMARY KEY (tm_player_id, tm_club_id, temporada)
);

CREATE TABLE IF NOT EXISTS mapa_clubes (
    espn_team_id TEXT NOT NULL,
    temporada    INTEGER NOT NULL,
    tm_club_id   TEXT,
    afinidade    REAL,
    PRIMARY KEY (espn_team_id, temporada)
);

CREATE TABLE IF NOT EXISTS coletas (
    chave    TEXT PRIMARY KEY,   -- ex.: "espn_calendario:A:2025"
    quando   TEXT
);

CREATE INDEX IF NOT EXISTS ix_atuacoes_jogador ON atuacoes(espn_player_id);
CREATE INDEX IF NOT EXISTS ix_partidas_liga ON partidas(liga, temporada);
"""


def conectar() -> sqlite3.Connection:
    CAMINHO_BANCO.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(CAMINHO_BANCO)
    con.row_factory = sqlite3.Row
    con.executescript(ESQUEMA)
    return con


@contextmanager
def banco():
    con = conectar()
    try:
        yield con
        con.commit()
    finally:
        con.close()


def marcar_coleta(con, chave: str):
    con.execute(
        "INSERT OR REPLACE INTO coletas(chave, quando) VALUES (?, datetime('now'))",
        (chave,),
    )


def ja_coletado(con, chave: str) -> bool:
    return con.execute("SELECT 1 FROM coletas WHERE chave = ?", (chave,)).fetchone() is not None
