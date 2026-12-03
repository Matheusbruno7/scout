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


def coletar_transfermarkt(con, cli, temporadas, ligas, limite_s, resta):
    for t in sorted(temporadas, reverse=True):
        for liga in ligas:
            if limite_s is not None and resta() < limite_s * 0.1:
                print("  tempo esgotado, o restante fica para a próxima execução")
                return
            try:
                transfermarkt.coletar_temporada(con, cli, liga, t)
            except SiteBloqueou as erro:
                # respeita o bloqueio: não tenta mais nenhuma página nesta execução
                print(f"  {erro}. Seguindo sem valores de mercado nesta execução.")
                return
            except Exception as erro:
                print(f"  Transfermarkt {liga} {t}: falhou ({erro})")


def coletar(temporadas, ligas, limite_s):
    inicio = time.time()

    def resta():
        return None if limite_s is None else max(0, limite_s - (time.time() - inicio))

    cli = Cliente()
    with banco() as con:
        print("1/5 ESPN: calendário de jogos")
        for t in temporadas:
            for liga in ligas:
                try:
                    novas = espn.coletar_calendario(con, cli, liga, t)
                    if novas:
                        print(f"  {liga} {t}: {novas} partidas novas")
                except Exception as erro:
                    print(f"  {liga} {t}: falhou ({erro})")

        print("2/5 ESPN: atuações dos jogadores")
        # reserva ~35% do tempo para Transfermarkt e vínculo
        espn.coletar_detalhes(con, cli, None if limite_s is None else resta() * 0.65)

        print("3/5 Transfermarkt: clubes e elencos")
        coletar_transfermarkt(con, cli, temporadas, ligas, limite_s, resta)

        print("4/5 Vínculo ESPN <-> Transfermarkt")
        vinculo.ligar_clubes(con)
        vinculo.ligar_jogadores(con, cli, limite_segundos=resta())

        print("5/5 ESPN: data de nascimento de quem joga regularmente (idade)")
        espn.completar_nascimentos(con, cli, limite_segundos=resta())
    print(f"  coleta terminou: {cli.requisicoes} requisições em {(time.time() - inicio) / 60:.1f} min")


def modelar():
    from modelos import elo as m_elo, fator_liga, metricas, ranking, relatorio

    with banco() as con:
        # situação da base e Elo: saem sempre, mesmo antes de existir ranking
        situacao = situacao_da_base(con)
        print("Modelo: Elo dos clubes")
        elo = m_elo.calcular_elo(con)
        clubes = pd.read_sql("SELECT espn_team_id, nome AS clube FROM clubes_espn", con)
        elo_nomes = elo.merge(clubes, on="espn_team_id", how="left")

        print("Modelo: métricas por 90")
        df = metricas.tabela_temporadas(con)
        if df.empty:
            print("  sem atuações ainda: publicando só a situação da base")
            relatorio.gravar(pd.DataFrame(), pd.DataFrame(), {"partidas": 0}, situacao, elo_nomes)
            return
        df = metricas.encolher(df)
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
        relatorio.gravar(rk, fatores, resumo, situacao, elo_nomes)
        print("Resultados gravados em resultados/:", resumo)


def situacao_da_base(con) -> list[dict]:
    """Quantos jogos e elencos já foram coletados por liga/temporada."""
    linhas = con.execute(
        """SELECT p.liga, p.temporada, COUNT(*) AS jogos, SUM(p.detalhada) AS detalhados,
                  (SELECT COUNT(*) FROM tm_clubes t WHERE t.liga = p.liga AND t.temporada = p.temporada
                     AND t.elenco_ok = 1) AS elencos
           FROM partidas p GROUP BY p.liga, p.temporada ORDER BY p.temporada, p.liga""").fetchall()
    return [dict(l) for l in linhas]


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
