"""
Ranking "jogadores da Série B com perfil de Série A" (seção 5.6).

Para cada jogador da B (com o mínimo de minutos):
  1. pega as métricas por 90 já "encolhidas" (amostra pequena puxada para a média);
  2. converte cada métrica para o nível da Série A com o fator de liga;
  3. calcula o percentil de cada métrica projetada contra os jogadores da Série A da MESMA
     posição e temporada (régua = quem jogou pelo menos 900 min na A);
  4. score de perfil (0-100) = média ponderada dos percentis das métricas do grupo;
  5. compara esse score com o dos TITULARES da A (1500+ min) da mesma posição:
     "pct_vs_titulares_A" = percentil do jogador entre os titulares da A.
     50 = desempenho projetado de um titular mediano da Série A.
  6. faixa de incerteza (p10-p90) repetindo o cálculo com os fatores de liga reamostrados;
  7. custo-benefício = pct_vs_titulares_A / raiz(valor em milhões de euros + 0,1),
     com bônus de 15% se o contrato termina em até 12 meses.
"""
from datetime import date

import numpy as np
import pandas as pd

from config import MIN_MINUTOS, MIN_MINUTOS_REFERENCIA_A, MIN_MINUTOS_TITULAR_A
from modelos.posicoes import METRICAS, METRICAS_DO_GRUPO


def _percentil(valores: np.ndarray, referencia: np.ndarray, sentido: int) -> np.ndarray:
    """Fração (0-1) da referência que o valor supera. Funciona com matrizes."""
    ref = np.sort(referencia[~np.isnan(referencia)])
    if len(ref) == 0:
        return np.full(np.shape(valores), np.nan)
    if sentido > 0:
        p = np.searchsorted(ref, valores, side="right") / len(ref)
    else:
        p = 1 - np.searchsorted(ref, valores, side="left") / len(ref)
    return np.where(np.isnan(valores), np.nan, p)


def _score(percentis: dict, pesos: dict) -> np.ndarray:
    """Média ponderada dos percentis, ignorando métricas sem valor."""
    num = den = 0
    for met, peso in pesos.items():
        p = percentis[met]
        ok = ~np.isnan(p)
        num = num + np.where(ok, p * peso, 0)
        den = den + np.where(ok, peso, 0)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(den > 0, num / den * 100, np.nan)


def _confianca(minutos, vinculado):
    if minutos >= 2000 and vinculado:
        return "alta"
    if minutos >= 1200:
        return "média"
    return "baixa"


def gerar_ranking(df: pd.DataFrame, fatores: pd.DataFrame, sorteios: dict,
                  elo: pd.DataFrame) -> pd.DataFrame:
    fator = fatores.set_index("metrica")["fator"].to_dict()
    hoje = pd.Timestamp(date.today())
    saida = []

    for temporada in sorted(df["temporada"].unique()):
        A = df[(df["liga"] == "A") & (df["temporada"] == temporada)]
        B = df[(df["liga"] == "B") & (df["temporada"] == temporada) & (df["minutos"] >= MIN_MINUTOS)]
        if A.empty or B.empty:
            continue
        for grupo, pesos in METRICAS_DO_GRUPO.items():
            ref = A[(A["grupo"] == grupo) & (A["minutos"] >= MIN_MINUTOS_REFERENCIA_A)]
            tit = A[(A["grupo"] == grupo) & (A["minutos"] >= MIN_MINUTOS_TITULAR_A)]
            cand = B[B["grupo"] == grupo]
            if len(ref) < 10 or len(tit) < 5 or cand.empty:
                continue

            # score dos titulares da A, medido contra a mesma régua (o corte de "perfil A")
            perc_tit = {m: _percentil(tit[m + "_enc"].to_numpy(float), ref[m + "_enc"].to_numpy(float),
                                      METRICAS[m][1]) for m in pesos}
            score_tit = np.sort(_score(perc_tit, pesos))
            score_tit = score_tit[~np.isnan(score_tit)]

            # projeção central
            perc, perc_boot = {}, {}
            n_sorteios = min(len(sorteios[m]) for m in pesos)
            for m in pesos:
                _, sentido, tipo = METRICAS[m]
                x = cand[m + "_enc"].to_numpy(float)
                r = ref[m + "_enc"].to_numpy(float)
                s = sorteios[m][:n_sorteios]
                if tipo == "razao":
                    proj, proj_b = x * fator[m], x[:, None] * s[None, :]
                else:
                    proj, proj_b = x + fator[m], x[:, None] + s[None, :]
                perc[m] = _percentil(proj, r, sentido)
                perc_boot[m] = _percentil(proj_b, r, sentido)
            score = _score(perc, pesos)
            score_b = _score(perc_boot, pesos)

            def vs_titulares(s):
                return np.where(np.isnan(s), np.nan,
                                np.searchsorted(score_tit, s, side="right") / len(score_tit) * 100)

            pct_tit = vs_titulares(score)
            pct_tit_b = vs_titulares(score_b)

            bloco = cand.copy()
            bloco["score_perfil"] = score.round(1)
            bloco["pct_vs_titulares_A"] = pct_tit.round(0)
            bloco["faixa_p10"] = np.nanpercentile(pct_tit_b, 10, axis=1).round(0)
            bloco["faixa_p90"] = np.nanpercentile(pct_tit_b, 90, axis=1).round(0)
            for m in pesos:
                bloco["perc_" + m] = (perc[m] * 100).round(0)
            saida.append(bloco)

    if not saida:
        return pd.DataFrame()
    r = pd.concat(saida, ignore_index=True)
    r["perfil_serie_A"] = r["pct_vs_titulares_A"] >= 50

    # contexto: força do time (Elo)
    r = r.merge(elo[["espn_team_id", "temporada", "elo"]], on=["espn_team_id", "temporada"], how="left")

    # custo
    # pd.to_numeric: se o Transfermarkt não respondeu, a coluna vem vazia (sem tipo numérico)
    r["valor_mi_eur"] = (pd.to_numeric(r["valor_eur"], errors="coerce") / 1e6).round(2)
    contrato = pd.to_datetime(r["contrato_ate"], errors="coerce")
    r["contrato_acabando"] = (contrato.notna() & (contrato <= hoje + pd.DateOffset(months=12))
                              & (contrato >= hoje - pd.DateOffset(months=1)))
    bonus = np.where(r["contrato_acabando"], 1.15, 1.0)
    r["custo_beneficio"] = (r["pct_vs_titulares_A"] / np.sqrt(r["valor_mi_eur"] + 0.1) * bonus).round(1)
    r["confianca"] = [_confianca(m, pd.notna(t)) for m, t in zip(r["minutos"], r["tm_player_id"])]
    return r.sort_values(["temporada", "custo_beneficio"], ascending=[True, False])
