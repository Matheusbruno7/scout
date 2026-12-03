"""
Transforma as atuações jogo a jogo em uma linha por jogador / liga / temporada,
com todas as métricas por 90 minutos (seção 5.1) e o grupo de posição.
"""
import numpy as np
import pandas as pd

from config import ENCOLHIMENTO_MINUTOS
from modelos.posicoes import (METRICAS, grupo_da_posicao_espn, grupo_da_posicao_tm)


def _por90(valor, minutos):
    return np.where(minutos > 0, valor / minutos * 90, np.nan)


def tabela_temporadas(con) -> pd.DataFrame:
    # ---------- atuações por jogador / clube / liga / temporada ----------
    at = pd.read_sql(
        """SELECT a.*, p.liga, p.temporada FROM atuacoes a
           JOIN partidas p ON p.event_id = a.event_id""", con)
    if at.empty:
        return pd.DataFrame()
    soma = ["minutos", "gols", "gols_penalti", "assistencias", "finalizacoes", "no_alvo",
            "faltas_cometidas", "faltas_sofridas", "amarelos", "vermelhos", "impedimentos",
            "defesas", "gols_sofridos_gk", "gols_pro_em_campo", "gols_contra_em_campo", "titular"]
    pc = (at.groupby(["espn_player_id", "espn_team_id", "liga", "temporada"])
            .agg(**{c: (c, "sum") for c in soma}, jogos=("event_id", "count"))
            .reset_index())

    # ---------- totais do time (para o cálculo on/off) ----------
    pa = pd.read_sql("SELECT * FROM partidas WHERE detalhada = 1", con)
    casa = pa.rename(columns={"mandante_id": "espn_team_id", "gols_mandante": "gp", "gols_visitante": "gc"})
    fora = pa.rename(columns={"visitante_id": "espn_team_id", "gols_visitante": "gp", "gols_mandante": "gc"})
    tt = (pd.concat([casa, fora])[["espn_team_id", "liga", "temporada", "gp", "gc"]]
            .groupby(["espn_team_id", "liga", "temporada"])
            .agg(jogos_time=("gp", "count"), gp_time=("gp", "sum"), gc_time=("gc", "sum"))
            .reset_index())
    pc = pc.merge(tt, on=["espn_team_id", "liga", "temporada"], how="left")
    pc["min_fora"] = (pc["jogos_time"] * 90 - pc["minutos"]).clip(lower=0)
    pc["gp_fora"] = pc["gp_time"] - pc["gols_pro_em_campo"]
    pc["gc_fora"] = pc["gc_time"] - pc["gols_contra_em_campo"]

    # clube principal = onde jogou mais minutos naquela liga/temporada
    principal = (pc.sort_values("minutos", ascending=False)
                   .drop_duplicates(["espn_player_id", "liga", "temporada"])
                   [["espn_player_id", "liga", "temporada", "espn_team_id"]])

    soma_tudo = soma + ["jogos", "min_fora", "gp_fora", "gc_fora", "jogos_time", "gp_time", "gc_time"]
    df = pc.groupby(["espn_player_id", "liga", "temporada"])[soma_tudo].sum().reset_index()
    df = df.merge(principal, on=["espn_player_id", "liga", "temporada"])

    # ---------- métricas por 90 ----------
    m = df["minutos"]
    gols_np = df["gols"] - df["gols_penalti"]
    df["gols_np90"] = _por90(gols_np, m)
    df["assist90"] = _por90(df["assistencias"], m)
    df["ga_np90"] = _por90(gols_np + df["assistencias"], m)
    df["final90"] = _por90(df["finalizacoes"], m)
    df["alvo90"] = _por90(df["no_alvo"], m)
    df["pct_alvo"] = np.where(df["finalizacoes"] >= 5, df["no_alvo"] / df["finalizacoes"].clip(lower=1), np.nan)
    df["conversao"] = np.where(df["finalizacoes"] >= 5, df["gols"] / df["finalizacoes"].clip(lower=1), np.nan)
    df["faltas_sof90"] = _por90(df["faltas_sofridas"], m)
    df["faltas_com90"] = _por90(df["faltas_cometidas"], m)
    df["cartoes90"] = _por90(df["amarelos"] + 3 * df["vermelhos"], m)
    df["defesas90"] = _por90(df["defesas"], m)
    chutes_no_gol = df["defesas"] + df["gols_sofridos_gk"]
    df["pct_defesas"] = np.where(chutes_no_gol >= 10, df["defesas"] / chutes_no_gol.clip(lower=1), np.nan)
    df["gc_campo90"] = _por90(df["gols_contra_em_campo"], m)
    saldo_on = _por90(df["gols_pro_em_campo"] - df["gols_contra_em_campo"], m)
    saldo_off = np.where(df["min_fora"] >= 450,
                         (df["gp_fora"] - df["gc_fora"]) / df["min_fora"].clip(lower=1) * 90, np.nan)
    saldo_time = (df["gp_time"] - df["gc_time"]) / (df["jogos_time"] * 90).clip(lower=1) * 90
    # quem quase nunca fica fora: compara com o saldo médio do time na temporada
    df["saldo_rel90"] = np.where(np.isnan(saldo_off), saldo_on - saldo_time, saldo_on - saldo_off)

    # ---------- cadastro, vínculo com Transfermarkt e posição ----------
    jog = pd.read_sql("SELECT espn_player_id, nome, nascimento AS nasc_espn, tm_player_id FROM jogadores_espn", con)
    df = df.merge(jog, on="espn_player_id", how="left")
    clubes = pd.read_sql("SELECT espn_team_id, nome AS clube FROM clubes_espn", con)
    df = df.merge(clubes, on="espn_team_id", how="left")

    mapa = pd.read_sql("SELECT espn_team_id, temporada, tm_club_id FROM mapa_clubes", con)
    df = df.merge(mapa, on=["espn_team_id", "temporada"], how="left")
    tm = pd.read_sql("SELECT tm_player_id, tm_club_id, temporada, posicao, nascimento, valor_eur, "
                     "contrato_ate FROM tm_elenco", con)
    df = df.merge(tm, on=["tm_player_id", "tm_club_id", "temporada"], how="left")
    # posição/nascimento de qualquer temporada, quando não achou no clube/temporada exatos
    tm_qualquer = (tm.sort_values("temporada", ascending=False)
                     .drop_duplicates("tm_player_id")
                     [["tm_player_id", "posicao", "nascimento"]]
                     .rename(columns={"posicao": "pos_alt", "nascimento": "nasc_alt"}))
    df = df.merge(tm_qualquer, on="tm_player_id", how="left")
    df["posicao"] = df["posicao"].fillna(df["pos_alt"])
    df["nascimento"] = df["nascimento"].fillna(df["nasc_alt"]).fillna(df["nasc_espn"])

    pos_espn = (at[at["posicao_espn"].notna() & (at["posicao_espn"] != "SUB")]
                  .groupby(["espn_player_id", "liga", "temporada"])["posicao_espn"]
                  .agg(lambda s: s.value_counts().index[0]).rename("posicao_espn").reset_index())
    df = df.merge(pos_espn, on=["espn_player_id", "liga", "temporada"], how="left")
    df["grupo"] = [grupo_da_posicao_tm(p) or grupo_da_posicao_espn(e)
                   for p, e in zip(df["posicao"], df["posicao_espn"])]
    # quem fez defesas como goleiro é goleiro, mesmo sem posição cadastrada
    df.loc[df["grupo"].isna() & (df["defesas"] > 0), "grupo"] = "GOL"

    ano_nasc = pd.to_datetime(df["nascimento"], errors="coerce").dt.year
    df["idade"] = df["temporada"] - ano_nasc
    df = df.drop(columns=["pos_alt", "nasc_alt", "nasc_espn"])
    return df


def encolher(df: pd.DataFrame, k: float = ENCOLHIMENTO_MINUTOS) -> pd.DataFrame:
    """Puxa cada métrica para a média do grupo na liga/temporada, com peso proporcional aos
    minutos jogados. Quem jogou pouco fica perto da média; quem jogou muito mantém o próprio número.
    Isso evita que 300 minutos inspirados virem 'craque' no ranking."""
    df = df.copy()
    for met in METRICAS:
        col = df[met]
        base = df[col.notna() & (df["minutos"] >= 300)]
        if base.empty:
            df[met + "_enc"] = col
            continue
        media = (base.assign(w=base["minutos"] * base[met])
                     .groupby(["liga", "temporada", "grupo"])
                     .apply(lambda g: g["w"].sum() / g["minutos"].sum(), include_groups=False)
                     .rename("media_" + met).reset_index())
        df = df.merge(media, on=["liga", "temporada", "grupo"], how="left")
        mu = df["media_" + met]
        df[met + "_enc"] = np.where(col.notna() & mu.notna(),
                                    (col * df["minutos"] + mu * k) / (df["minutos"] + k), col)
        df = df.drop(columns=["media_" + met])
    return df
