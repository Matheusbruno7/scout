"""
Rating Elo de todos os clubes (seção 5.4), calculado só com resultados de partidas.

A e B ficam numa escala única: quem sobe ou cai leva o rating junto, então dá para
comparar a força de um time da B com a de um da A.
Regras (inspiradas no World Football Elo): K = 20, mando de campo = +60 pontos,
vitória por 2 gols vale 1,5x e por 3+ gols vale (11 + saldo) / 8.
"""
import pandas as pd

K = 20
MANDO = 60
INICIAL = {"A": 1550, "B": 1400}


def _peso_saldo(saldo: int) -> float:
    saldo = abs(saldo)
    if saldo <= 1:
        return 1.0
    if saldo == 2:
        return 1.5
    return (11 + saldo) / 8


def calcular_elo(con) -> pd.DataFrame:
    pa = pd.read_sql("SELECT * FROM partidas ORDER BY data", con)
    rating: dict[str, float] = {}
    fim_temporada = {}
    for p in pa.itertuples():
        for t in (p.mandante_id, p.visitante_id):
            rating.setdefault(t, INICIAL.get(p.liga, 1450))
        rm, rv = rating[p.mandante_id], rating[p.visitante_id]
        esperado_m = 1 / (1 + 10 ** ((rv - (rm + MANDO)) / 400))
        saldo = p.gols_mandante - p.gols_visitante
        real_m = 1.0 if saldo > 0 else 0.5 if saldo == 0 else 0.0
        delta = K * _peso_saldo(saldo) * (real_m - esperado_m)
        rating[p.mandante_id] = rm + delta
        rating[p.visitante_id] = rv - delta
        fim_temporada[(p.mandante_id, p.temporada, p.liga)] = rating[p.mandante_id]
        fim_temporada[(p.visitante_id, p.temporada, p.liga)] = rating[p.visitante_id]
    return pd.DataFrame(
        [{"espn_team_id": t, "temporada": temp, "liga": liga, "elo": round(v, 1)}
         for (t, temp, liga), v in fim_temporada.items()],
        columns=["espn_team_id", "temporada", "liga", "elo"])
