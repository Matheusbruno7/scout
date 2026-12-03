"""
Coletor da ESPN (API pública usada pelo próprio site da ESPN).

Duas etapas:
  1. calendário: lista todos os jogos de uma liga/temporada (1 requisição por temporada);
  2. detalhes: para cada jogo, baixa escalações e estatísticas de cada jogador.

O que a ESPN oferece por jogador e por jogo (Séries A e B):
  titular/reserva, minuto de entrada e saída, gols (com indicação de pênalti), assistências,
  finalizações, finalizações no alvo, faltas cometidas e sofridas, cartões, impedimentos,
  e para goleiros defesas e gols sofridos. Também a linha do tempo dos gols, que usamos para
  calcular o saldo de gols do time com o jogador em campo.
"""
import re
import time
from datetime import date

from config import LIGAS
from coleta.cliente import Cliente
from dados.banco import ja_coletado, marcar_coleta

BASE = "https://site.api.espn.com/apis/site/v2/sports/soccer"


# ------------------------------------------------------------------
# Utilitários
# ------------------------------------------------------------------
def minuto_do_relogio(texto: str | None) -> float | None:
    """Converte o relógio da ESPN em minutos.
    "63'" -> 63 ; "45'+2'" -> 45.02 (acréscimos ficam como fração, para manter a ordem
    dos eventos sem passar do minuto seguinte do 2º tempo)."""
    if not texto:
        return None
    m = re.match(r"\s*(\d+)'?(?:\s*\+\s*(\d+)'?)?", texto)
    if not m:
        return None
    base = float(m.group(1))
    extra = float(m.group(2) or 0)
    return base + min(extra, 99) / 100


def _estat(jogador: dict) -> dict:
    return {s.get("name"): s.get("value") or 0 for s in jogador.get("stats", [])}


def _placar_do_texto(texto: str | None):
    """Extrai o placar após o gol de textos como 'Goal!  Bahia 0, Cruzeiro 1. ...'"""
    if not texto:
        return None
    m = re.search(r"\s(\d+),\s+[^,.]*?\s(\d+)\.", texto)
    if not m:
        return None
    return int(m.group(1)), int(m.group(2))


# ------------------------------------------------------------------
# 1) Calendário
# ------------------------------------------------------------------
def coletar_calendario(con, cli: Cliente, liga: str, temporada: int) -> int:
    """Grava as partidas encerradas de uma liga/temporada. Devolve quantas partidas novas."""
    chave = f"espn_calendario:{liga}:{temporada}"
    temporada_encerrada = temporada < date.today().year
    if temporada_encerrada and ja_coletado(con, chave):
        return 0

    codigo = LIGAS[liga]["espn"]
    url = f"{BASE}/{codigo}/scoreboard?dates={temporada}&limit=1000"
    dados = cli.json(url, cache=False)
    novas = 0
    for ev in dados.get("events", []):
        status = ev.get("status", {}).get("type", {})
        if not status.get("completed"):
            continue
        comp = ev["competitions"][0]
        lados = {c["homeAway"]: c for c in comp["competitors"]}
        if "home" not in lados or "away" not in lados:
            continue
        for c in lados.values():
            con.execute(
                "INSERT OR REPLACE INTO clubes_espn(espn_team_id, nome) VALUES (?, ?)",
                (c["team"]["id"], c["team"].get("displayName")),
            )
        cur = con.execute(
            """INSERT OR IGNORE INTO partidas(event_id, liga, temporada, data, mandante_id,
               visitante_id, gols_mandante, gols_visitante) VALUES (?,?,?,?,?,?,?,?)""",
            (ev["id"], liga, temporada, ev.get("date"),
             lados["home"]["team"]["id"], lados["away"]["team"]["id"],
             int(lados["home"].get("score") or 0), int(lados["away"].get("score") or 0)),
        )
        novas += cur.rowcount
    if temporada_encerrada:
        marcar_coleta(con, chave)
    con.commit()
    return novas


# ------------------------------------------------------------------
# 2) Detalhes de uma partida
# ------------------------------------------------------------------
def _linha_do_tempo_gols(resumo: dict, mandante_id: str, visitante_id: str):
    """Lista de (minuto, id_do_time_que_marcou) para cada gol da partida."""
    gols = []
    placar = (0, 0)
    for ev in resumo.get("keyEvents", []):
        if not ev.get("scoringPlay"):
            continue
        t = minuto_do_relogio(ev.get("clock", {}).get("displayValue"))
        if t is None:
            continue
        # Preferimos descobrir quem marcou pela mudança do placar (funciona até em gol contra)
        novo = _placar_do_texto(ev.get("text"))
        time_id = None
        if novo and novo != placar:
            if novo[0] > placar[0]:
                time_id = mandante_id
            elif novo[1] > placar[1]:
                time_id = visitante_id
            placar = novo
        if time_id is None:
            time_id = ev.get("team", {}).get("id")
        if time_id:
            gols.append((t, time_id))
    return gols


def _janela_em_campo(jogador: dict):
    """Devolve (entrada, saída) em minutos, ou None se não entrou em campo."""
    if not (jogador.get("starter") or jogador.get("subbedIn")):
        return None
    lances = jogador.get("plays", []) or []
    subs = [minuto_do_relogio(p.get("clock", {}).get("displayValue"))
            for p in lances if p.get("substitution")]
    subs = [s for s in subs if s is not None]
    vermelho = [minuto_do_relogio(p.get("clock", {}).get("displayValue"))
                for p in lances if p.get("redCard")]
    vermelho = [v for v in vermelho if v is not None]

    entrada = 0.0
    if jogador.get("subbedIn") and not jogador.get("starter"):
        entrada = min(subs) if subs else 75.0  # sem minuto: supõe entrada no fim
    saida = 90.99
    if jogador.get("subbedOut"):
        saidas = [s for s in subs if s > entrada] or ([max(subs)] if subs else [])
        if saidas:
            saida = max(saidas)
    if vermelho:
        saida = min(saida, min(vermelho))
    return entrada, saida


def coletar_partida(con, cli: Cliente, event_id: str, liga: str, mandante_id: str, visitante_id: str):
    codigo = LIGAS[liga]["espn"]
    resumo = cli.json(f"{BASE}/{codigo}/summary?event={event_id}", cache=False)
    gols = _linha_do_tempo_gols(resumo, mandante_id, visitante_id)

    for lado in resumo.get("rosters", []):
        team_id = lado.get("team", {}).get("id")
        for j in lado.get("roster", []) or []:
            janela = _janela_em_campo(j)
            if janela is None:
                continue
            entrada, saida = janela
            minutos = max(1, int(min(saida, 90.99)) - int(min(entrada, 90)))
            atleta = j.get("athlete", {})
            pid = atleta.get("id")
            if not pid:
                continue
            nome = atleta.get("displayName")
            completo = atleta.get("fullName") or nome
            sobrenome = atleta.get("lastName")
            if sobrenome and sobrenome not in (completo or ""):
                completo = f"{completo} {sobrenome}"
            con.execute(
                """INSERT INTO jogadores_espn(espn_player_id, nome, nome_completo) VALUES (?,?,?)
                   ON CONFLICT(espn_player_id) DO UPDATE SET nome=excluded.nome,
                   nome_completo=excluded.nome_completo""",
                (pid, nome, completo),
            )
            e = _estat(j)
            lances = j.get("plays", []) or []
            gols_pen = sum(1 for p in lances if p.get("scoringPlay") and p.get("penaltyKick")
                           and not p.get("didAssist") and not p.get("ownGoal"))
            gp = sum(1 for t, tid in gols if tid == team_id and entrada < t <= saida)
            gc = sum(1 for t, tid in gols if tid != team_id and entrada < t <= saida)
            con.execute(
                """INSERT OR REPLACE INTO atuacoes VALUES
                   (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (event_id, pid, team_id, (j.get("position") or {}).get("abbreviation"),
                 1 if j.get("starter") else 0, entrada, saida, minutos,
                 int(e.get("totalGoals", 0)), gols_pen, int(e.get("ownGoals", 0)),
                 int(e.get("goalAssists", 0)), int(e.get("totalShots", 0)),
                 int(e.get("shotsOnTarget", 0)), int(e.get("foulsCommitted", 0)),
                 int(e.get("foulsSuffered", 0)), int(e.get("yellowCards", 0)),
                 int(e.get("redCards", 0)), int(e.get("offsides", 0)),
                 int(e.get("saves", 0)), int(e.get("goalsConceded", 0)),
                 int(e.get("shotsFaced", 0)), gp, gc),
            )
    con.execute("UPDATE partidas SET detalhada = 1 WHERE event_id = ?", (event_id,))


def coletar_detalhes(con, cli: Cliente, limite_segundos: float | None = None) -> int:
    """Baixa os detalhes de todas as partidas ainda não detalhadas.
    Para sozinho quando o tempo acaba (o resto fica para a próxima execução)."""
    inicio = time.time()
    pendentes = con.execute(
        "SELECT event_id, liga, temporada, mandante_id, visitante_id FROM partidas "
        "WHERE detalhada = 0 ORDER BY temporada DESC, data"
    ).fetchall()
    print(f"  ESPN: {len(pendentes)} partidas para detalhar")
    feitas = 0
    for p in pendentes:
        if limite_segundos and time.time() - inicio > limite_segundos:
            print("  ESPN: tempo esgotado, o restante fica para a próxima execução")
            break
        try:
            coletar_partida(con, cli, p["event_id"], p["liga"], p["mandante_id"], p["visitante_id"])
        except Exception as erro:  # um jogo com problema não derruba a coleta
            print(f"    partida {p['event_id']} falhou: {erro}")
            continue
        feitas += 1
        if feitas % 100 == 0:
            con.commit()
            print(f"    {feitas}/{len(pendentes)} partidas detalhadas")
    con.commit()
    return feitas


def completar_nascimentos(con, cli: Cliente, limite_segundos: float | None = None) -> int:
    """Busca na ESPN a data de nascimento de quem tem minutos suficientes para o ranking
    e ainda não tem idade conhecida (nem pelo Transfermarkt). Garante a coluna de idade
    mesmo quando o Transfermarkt bloqueia o acesso."""
    from config import MIN_MINUTOS
    inicio = time.time()
    pendentes = [r[0] for r in con.execute(
        """SELECT j.espn_player_id FROM jogadores_espn j
           WHERE j.nascimento IS NULL AND j.dob_consultado = 0
             AND j.espn_player_id IN (
                 SELECT a.espn_player_id FROM atuacoes a JOIN partidas p ON p.event_id = a.event_id
                 GROUP BY a.espn_player_id, p.liga, p.temporada HAVING SUM(a.minutos) >= ?)""",
        (MIN_MINUTOS,))]
    print(f"  ESPN: {len(pendentes)} jogadores sem data de nascimento")
    feitos = 0
    for pid in pendentes:
        if limite_segundos is not None and time.time() - inicio > limite_segundos:
            print("  tempo esgotado, o restante fica para a próxima execução")
            break
        coletar_nascimento(con, cli, pid, cache=False)
        feitos += 1
        if feitos % 200 == 0:
            con.commit()
    con.commit()
    return feitos


def coletar_nascimento(con, cli: Cliente, espn_player_id: str, cache: bool = True) -> str | None:
    """Consulta a data de nascimento de um jogador na ESPN (usado só quando o nome não basta
    para achar o jogador no Transfermarkt). Formato da ESPN: M/D/AAAA."""
    url = f"https://site.web.api.espn.com/apis/common/v3/sports/soccer/athletes/{espn_player_id}"
    try:
        a = cli.json(url, cache=cache).get("athlete", {})
    except Exception:
        a = {}
    nasc = None
    dob = a.get("displayDOB")
    m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", dob or "")
    if m:
        mes, dia, ano = int(m.group(1)), int(m.group(2)), int(m.group(3))
        nasc = f"{ano:04d}-{mes:02d}-{dia:02d}"
    con.execute(
        "UPDATE jogadores_espn SET nascimento = COALESCE(?, nascimento), dob_consultado = 1 "
        "WHERE espn_player_id = ?", (nasc, espn_player_id))
    return nasc
