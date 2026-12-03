"""
Fator de força da liga B -> A (seção 5.3, o coração do modelo).

Usamos os jogadores que mudaram de divisão de uma temporada para a seguinte:
  - SUBIRAM: jogaram a B no ano t e a A no ano t+1;
  - CAÍRAM: jogaram a A no ano t e a B no ano t+1.
Para cada métrica comparamos o desempenho por 90 do mesmo jogador nas duas divisões.

Quem sobe costuma vir de uma temporada acima da própria média (e "regride" depois); quem cai,
de uma abaixo. Combinar as duas direções (média geométrica) cancela boa parte desse viés e
também o efeito de envelhecer um ano.

  métricas "razao":     fator = raiz( (A/B dos que subiram) x (A/B dos que caíram) )
                        produção na A esperada = produção na B x fator
  métricas "diferenca": fator = média( (A−B dos que subiram), (A−B dos que caíram) )
                        produção na A esperada = produção na B + fator

A incerteza vem de reamostrar os jogadores (bootstrap): faixa de 80% (p10 a p90).
"""
import numpy as np
import pandas as pd

from config import MIN_MINUTOS_FATOR, SORTEIOS_INCERTEZA
from modelos.posicoes import METRICAS


def pares_de_mudanca(df: pd.DataFrame) -> pd.DataFrame:
    base = df[df["minutos"] >= MIN_MINUTOS_FATOR]
    a = base[base["liga"] == "A"].set_index(["espn_player_id", "temporada"])
    b = base[base["liga"] == "B"].set_index(["espn_player_id", "temporada"])
    pares = []
    for direcao, origem, destino in (("subiu", b, a), ("caiu", a, b)):
        o = origem.reset_index()
        o["temporada_destino"] = o["temporada"] + 1
        d = destino.reset_index().rename(columns={"temporada": "temporada_destino"})
        j = o.merge(d, on=["espn_player_id", "temporada_destino"], suffixes=("_o", "_d"))
        j["direcao"] = direcao
        pares.append(j)
    pares = pd.concat(pares, ignore_index=True)
    # deixa sempre como colunas _A e _B, qualquer que seja a direção
    for met in list(METRICAS) + ["minutos"]:
        sobe = pares["direcao"] == "subiu"
        pares[met + "_A"] = np.where(sobe, pares[met + "_d"], pares[met + "_o"])
        pares[met + "_B"] = np.where(sobe, pares[met + "_o"], pares[met + "_d"])
    pares["peso"] = np.minimum(pares["minutos_A"], pares["minutos_B"])
    pares["grupo"] = pares["grupo_o"].fillna(pares["grupo_d"])
    return pares


def _estimar(p: pd.DataFrame, met: str, tipo: str) -> float:
    resultados = []
    for direcao in ("subiu", "caiu"):
        q = p[p["direcao"] == direcao]
        q = q[q[met + "_A"].notna() & q[met + "_B"].notna()]
        if len(q) < 5:
            return np.nan
        w = q["peso"]
        mA = np.average(q[met + "_A"], weights=w)
        mB = np.average(q[met + "_B"], weights=w)
        if tipo == "razao":
            if mB <= 0 or mA <= 0:
                return np.nan
            resultados.append(mA / mB)
        else:
            resultados.append(mA - mB)
    if tipo == "razao":
        return float(np.sqrt(resultados[0] * resultados[1]))
    return float(np.mean(resultados))


def calcular_fatores(df: pd.DataFrame, semente: int = 7):
    """Devolve (tabela_resumo, sorteios) onde sorteios[métrica] = array com os fatores reamostrados."""
    pares = pares_de_mudanca(df)
    rng = np.random.default_rng(semente)
    resumo, sorteios = [], {}
    sobe = pares[pares["direcao"] == "subiu"]
    cai = pares[pares["direcao"] == "caiu"]
    # reamostra os jogadores uma vez por sorteio e calcula todas as métricas nele
    boot_todas = {met: [] for met in METRICAS}
    if len(sobe) and len(cai):
        for _ in range(SORTEIOS_INCERTEZA):
            amostra = pd.concat([sobe.sample(len(sobe), replace=True, random_state=rng),
                                 cai.sample(len(cai), replace=True, random_state=rng)])
            for met, (_, _, tipo) in METRICAS.items():
                boot_todas[met].append(_estimar(amostra, met, tipo))
    for met, (nome, _, tipo) in METRICAS.items():
        valido = pares[pares[met + "_A"].notna() & pares[met + "_B"].notna()]
        central = _estimar(pares, met, tipo)
        boot = np.array([x for x in boot_todas[met] if not np.isnan(x)])
        if np.isnan(central) or len(boot) == 0:
            # sem dados suficientes: não converte (fator neutro) e avisa
            central = 1.0 if tipo == "razao" else 0.0
            boot = np.full(SORTEIOS_INCERTEZA, central)
            obs = "amostra insuficiente: fator neutro"
        else:
            obs = ""
        sorteios[met] = boot
        resumo.append({
            "metrica": met, "descricao": nome, "tipo": tipo, "fator": round(central, 3),
            "p10": round(float(np.percentile(boot, 10)), 3),
            "p90": round(float(np.percentile(boot, 90)), 3),
            "n_subiram": int((valido["direcao"] == "subiu").sum()),
            "n_cairam": int((valido["direcao"] == "caiu").sum()),
            "observacao": obs,
        })
    return pd.DataFrame(resumo), sorteios, pares
