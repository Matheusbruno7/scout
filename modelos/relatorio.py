"""
Grava os resultados em resultados/ (arquivos que o robô envia para o GitHub):
  RANKING.md                 - leitura rápida: top por posição da temporada mais recente
  ranking_serie_b_<ano>.csv  - ranking completo de cada temporada (abre no Excel)
  fatores_liga.md / .csv     - os fatores B -> A com a faixa de incerteza
"""
import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from config import MIN_MINUTOS, PASTA_RESULTADOS
from modelos.posicoes import GRUPOS, METRICAS, METRICAS_DO_GRUPO

COLUNAS = ["nome", "clube", "grupo", "posicao", "idade", "jogos", "minutos", "gols", "assistencias",
           "score_perfil", "pct_vs_titulares_A", "faixa_p10", "faixa_p90", "perfil_serie_A",
           "valor_mi_eur", "contrato_ate", "contrato_acabando", "custo_beneficio", "confianca",
           "elo", "espn_player_id", "tm_player_id"]


def _md_tabela(df: pd.DataFrame) -> str:
    def fmt(v):
        if isinstance(v, float):
            return "" if pd.isna(v) else f"{v:g}"
        return "" if v is None or (not isinstance(v, str) and pd.isna(v)) else str(v)
    linhas = ["| " + " | ".join(df.columns) + " |", "|" + "---|" * len(df.columns)]
    for _, r in df.iterrows():
        linhas.append("| " + " | ".join(fmt(v) for v in r.values) + " |")
    return "\n".join(linhas)


def _limpo(v):
    """Converte valores do pandas/numpy em algo que o JSON aceita (NaN -> null)."""
    if v is None:
        return None
    if isinstance(v, (bool, np.bool_)):
        return bool(v)
    if isinstance(v, (int, np.integer)):
        return int(v)
    if isinstance(v, (float, np.floating)):
        return None if np.isnan(v) else round(float(v), 3)
    if isinstance(v, str):
        return v
    return None if pd.isna(v) else str(v)


def gravar_json(ranking: pd.DataFrame, fatores: pd.DataFrame, resumo_base: dict,
                situacao: list | None = None, elo: pd.DataFrame | None = None):
    """dados.json: tudo que a página (index.html) precisa, num arquivo só."""
    campos = {"nome": "nome", "clube": "clube", "grupo": "grupo", "posicao": "posicao",
              "idade": "idade", "jogos": "jogos", "minutos": "minutos", "gols": "gols",
              "assistencias": "assist", "score_perfil": "score", "pct_vs_titulares_A": "pct",
              "faixa_p10": "p10", "faixa_p90": "p90", "perfil_serie_A": "perfilA",
              "valor_mi_eur": "valor", "contrato_ate": "contrato", "contrato_acabando": "acabando",
              "custo_beneficio": "cb", "confianca": "conf", "elo": "elo",
              "espn_player_id": "espn", "tm_player_id": "tm"}
    temporadas = {}
    for temp, bloco in (ranking.groupby("temporada") if not ranking.empty else []):
        linhas = []
        for _, r in bloco.iterrows():
            item = {curto: _limpo(r.get(longo)) for longo, curto in campos.items()}
            mets = METRICAS_DO_GRUPO.get(r["grupo"], {})
            item["perc"] = {m: _limpo(r.get("perc_" + m)) for m in mets}
            item["val"] = {m: _limpo(r.get(m)) for m in mets}
            linhas.append(item)
        temporadas[str(int(temp))] = linhas
    # força dos clubes na temporada mais recente de cada liga
    elo_lista = []
    if elo is not None and not elo.empty:
        ult = elo["temporada"].max()
        for r in elo[elo["temporada"] == ult].sort_values("elo", ascending=False).itertuples():
            elo_lista.append({"clube": _limpo(getattr(r, "clube", None)), "liga": r.liga,
                              "temporada": int(r.temporada), "elo": _limpo(r.elo)})
    fator_pronto = (not fatores.empty) and bool((fatores["observacao"] == "").any())
    dados = {
        "fator_pronto": fator_pronto,
        "situacao": [{k: _limpo(v) for k, v in s.items()} for s in (situacao or [])],
        "elo": elo_lista,
        "atualizado": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
        "resumo": {k: _limpo(v) for k, v in resumo_base.items()},
        "min_minutos": MIN_MINUTOS,
        "grupos": GRUPOS,
        "metricas": {m: {"nome": n, "sentido": s} for m, (n, s, _) in METRICAS.items()},
        "metricas_do_grupo": METRICAS_DO_GRUPO,
        "fatores": [{k: _limpo(v) for k, v in f.items()} for f in fatores.to_dict("records")],
        "temporadas": temporadas,
    }
    with open(PASTA_RESULTADOS / "dados.json", "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, separators=(",", ":"))


def gravar(ranking: pd.DataFrame, fatores: pd.DataFrame, resumo_base: dict,
           situacao: list | None = None, elo: pd.DataFrame | None = None):
    PASTA_RESULTADOS.mkdir(parents=True, exist_ok=True)
    gravar_json(ranking, fatores, resumo_base, situacao, elo)
    if fatores.empty:
        return
    fatores.to_csv(PASTA_RESULTADOS / "fatores_liga.csv", index=False, encoding="utf-8-sig")

    with open(PASTA_RESULTADOS / "fatores_liga.md", "w", encoding="utf-8") as f:
        f.write("# Fatores de força de liga: Série B → Série A\n\n")
        f.write("Como ler: para métricas do tipo *razão*, a produção na Série A esperada é a produção "
                "na B multiplicada pelo fator (0,70 = rende 70% do que rendia na B). Para *diferença*, "
                "soma-se o fator. A faixa p10–p90 é a incerteza (bootstrap dos jogadores).\n\n")
        f.write("Calculado com jogadores que subiram da B para a A (e caíram da A para a B) de uma "
                "temporada para a seguinte, com pelo menos 450 minutos em cada uma.\n\n")
        f.write(_md_tabela(fatores[["descricao", "tipo", "fator", "p10", "p90", "n_subiram",
                                    "n_cairam", "observacao"]]))
        f.write("\n")

    if ranking.empty:
        return
    for temp, bloco in ranking.groupby("temporada"):
        cols = [c for c in COLUNAS if c in bloco.columns]
        bloco[cols].to_csv(PASTA_RESULTADOS / f"ranking_serie_b_{temp}.csv",
                           index=False, encoding="utf-8-sig", sep=";", decimal=",")

    ult = ranking["temporada"].max()
    atual = ranking[ranking["temporada"] == ult]
    with open(PASTA_RESULTADOS / "RANKING.md", "w", encoding="utf-8") as f:
        f.write(f"# Série B {ult}: jogadores com perfil de Série A\n\n")
        f.write(f"Atualizado em {datetime.now():%d/%m/%Y %H:%M} (UTC). "
                f"Mínimo de {MIN_MINUTOS} minutos na temporada.\n\n")
        f.write("**Como ler**\n\n"
                "- **% vs titulares A**: onde o desempenho do jogador, convertido para o nível da "
                "Série A, ficaria entre os titulares da A na mesma posição. 50 = titular mediano da A.\n"
                "- **faixa**: incerteza da conversão entre ligas (80% de chance de estar entre os dois números).\n"
                "- **custo-benefício**: % vs titulares ÷ raiz(valor de mercado em mi € + 0,1); "
                "+15% se o contrato acaba em até 12 meses.\n"
                "- **confiança**: alta (2000+ min e cadastro no Transfermarkt), média (1200+ min), baixa.\n\n")
        f.write("Base de dados: " + ", ".join(f"{k}: {v}" for k, v in resumo_base.items()) + "\n\n")

        mostrar = {"nome": "Jogador", "clube": "Clube", "idade": "Idade", "minutos": "Min",
                   "pct_vs_titulares_A": "% vs titulares A", "faixa": "Faixa",
                   "valor_mi_eur": "Valor (mi €)", "contrato_ate": "Contrato até",
                   "custo_beneficio": "Custo-benefício", "confianca": "Confiança"}

        def preparar(df):
            df = df.copy()
            df["faixa"] = df["faixa_p10"].map("{:.0f}".format) + "–" + df["faixa_p90"].map("{:.0f}".format)
            df["idade"] = df["idade"].map(lambda v: "" if pd.isna(v) else f"{v:.0f}")
            df["minutos"] = df["minutos"].map("{:.0f}".format)
            return df[list(mostrar)].rename(columns=mostrar)

        f.write("## Top 25 geral por custo-benefício (só quem tem perfil de Série A)\n\n")
        top = atual[atual["perfil_serie_A"]].sort_values("custo_beneficio", ascending=False).head(25)
        f.write(_md_tabela(preparar(top)) + "\n\n")

        for g, nome in GRUPOS.items():
            bloco = atual[atual["grupo"] == g]
            if bloco.empty:
                continue
            f.write(f"## {nome}\n\n")
            f.write(f"{int(bloco['perfil_serie_A'].sum())} de {len(bloco)} jogadores da B projetam "
                    "desempenho de titular mediano da A ou melhor.\n\n")
            melhores = bloco.sort_values("pct_vs_titulares_A", ascending=False).head(10)
            f.write("**Melhor desempenho projetado**\n\n" + _md_tabela(preparar(melhores)) + "\n\n")
            baratos = (bloco[bloco["perfil_serie_A"]]
                       .sort_values("custo_beneficio", ascending=False).head(10))
            if not baratos.empty:
                f.write("**Melhor custo-benefício (com perfil de A)**\n\n" + _md_tabela(preparar(baratos)) + "\n\n")
        f.write("---\nMétricas de cada posição e pesos: `modelos/posicoes.py`. "
                "Fatores de liga: [fatores_liga.md](fatores_liga.md).\n")
