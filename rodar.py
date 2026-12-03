"""
Ponto de entrada do robô.

Exemplos:
  python rodar.py tudo                          # coleta + modelo (o que o GitHub Actions roda)
  python rodar.py coletar --temporadas 2024-2026
  python rodar.py modelar
  python rodar.py tudo --limite-minutos 300     # para a coleta a tempo de salvar tudo
"""
import argparse
import sys
import time

# o Windows às vezes usa outra codificação no terminal; garante acentos corretos
sys.stdout.reconfigure(encoding="utf-8")

import pandas as pd

from config import LIGAS, TEMPORADAS
from coleta import espn, transfermarkt, vinculo
from coleta.cliente import Cliente, SiteBloqueou
from dados.banco import banco


def faixa_temporadas(texto: str | None) -> list[int]:
    if not texto:
        return TEMPORADAS
    if "-" in texto:
        a, b = texto.split("-")
        return list(range(int(a), int(b) + 1))
    return [int(t) for t in texto.split(",")]


def coletar(temporadas, ligas, limite_s):
    inicio = time.time()

    def resta():
        return None if limite_s is None else max(0, limite_s - (time.time() - inicio))

    cli = Cliente()
    with banco() as con:
        print("1/4 ESPN: calendário de jogos")
        for t in temporadas:
            for liga in ligas:
                try:
                    novas = espn.coletar_calendario(con, cli, liga, t)
                    if novas:
                        print(f"  {liga} {t}: {novas} partidas novas")
                except Exception as erro:
                    print(f"  {liga} {t}: falhou ({erro})")

        print("2/4 ESPN: atuações dos jogadores")
        # reserva ~35% do tempo para Transfermarkt e vínculo
        espn.coletar_detalhes(con, cli, None if limite_s is None else resta() * 0.65)

        print("3/4 Transfermarkt: clubes e elencos")
        for t in sorted(temporadas, reverse=True):
            for liga in ligas:
                if limite_s is not None and resta() < limite_s * 0.1:
                    print("  tempo esgotado, o restante fica para a próxima execução")
                    break
                try:
                    transfermarkt.coletar_temporada(con, cli, liga, t)
                except SiteBloqueou as erro:
                    print(f"  Transfermarkt bloqueou o acesso: {erro}. Seguindo sem ele.")
                    break
                except Exception as erro:
                    print(f"  Transfermarkt {liga} {t}: falhou ({erro})")

        print("4/4 Vínculo ESPN <-> Transfermarkt")
        vinculo.ligar_clubes(con)
        vinculo.ligar_jogadores(con, cli, limite_segundos=resta())
    print(f"  coleta terminou: {cli.requisicoes} requisições em {(time.time() - inicio) / 60:.1f} min")


def modelar():
    from modelos import elo as m_elo, fator_liga, metricas, ranking, relatorio

    with banco() as con:
        print("Modelo: métricas por 90")
        df = metricas.tabela_temporadas(con)
        if df.empty:
            print("  sem dados ainda: rode a coleta primeiro")
            return
        df = metricas.encolher(df)
        print("Modelo: Elo dos clubes")
        elo = m_elo.calcular_elo(con)
        print("Modelo: fator de liga B -> A")
        fatores, sorteios, pares = fator_liga.calcular_fatores(df)
        print(fatores[["metrica", "fator", "p10", "p90", "n_subiram", "n_cairam"]].to_string(index=False))
        print("Modelo: ranking")
        rk = ranking.gerar_ranking(df, fatores, sorteios, elo)

        # guarda tudo no banco para consultas futuras (painel da Fase 4)
        df.to_sql("metricas_temporada", con, if_exists="replace", index=False)
        fatores.to_sql("fatores_liga", con, if_exists="replace", index=False)
        elo.to_sql("elo_clubes", con, if_exists="replace", index=False)
        if not rk.empty:
            rk.to_sql("ranking", con, if_exists="replace", index=False)

        n_jog = df["espn_player_id"].nunique()
        n_vinc = df.drop_duplicates("espn_player_id")["tm_player_id"].notna().sum()
        resumo = {
            "partidas": con.execute("SELECT COUNT(*) FROM partidas WHERE detalhada = 1").fetchone()[0],
            "temporadas": f"{df['temporada'].min()}–{df['temporada'].max()}",
            "jogadores": n_jog,
            "ligados ao Transfermarkt": f"{n_vinc / max(n_jog, 1):.0%}",
            "pares B↔A para o fator": len(pares),
        }
        relatorio.gravar(rk, fatores, resumo)
        print("Resultados gravados em resultados/:", resumo)


def main():
    p = argparse.ArgumentParser(description="Robô Scout - Moneyball do futebol brasileiro")
    p.add_argument("acao", choices=["coletar", "modelar", "tudo"])
    p.add_argument("--temporadas", help="ex.: 2018-2026 ou 2024,2025")
    p.add_argument("--ligas", default="A,B")
    p.add_argument("--limite-minutos", type=float, help="tempo máximo de coleta")
    a = p.parse_args()
    temporadas = faixa_temporadas(a.temporadas)
    ligas = [l for l in a.ligas.split(",") if l in LIGAS]
    limite = a.limite_minutos * 60 if a.limite_minutos else None
    if a.acao in ("coletar", "tudo"):
        coletar(temporadas, ligas, limite)
    if a.acao in ("modelar", "tudo"):
        modelar()


if __name__ == "__main__":
    pd.set_option("display.width", 160)
    main()
