"""
Liga os dados da ESPN (desempenho) aos do Transfermarkt (posição, idade, valor, contrato).

1. Clubes: em cada liga/temporada, o clube da ESPN é ligado ao clube do Transfermarkt
   com quem divide MAIS JOGADORES de mesmo nome. Isso dispensa tabelas de apelidos de clubes.
2. Jogadores: dentro do clube/temporada já ligados, procura o nome mais parecido.
   Se o nome não basta (apelidos, homônimos), consulta a data de nascimento na ESPN
   e procura no elenco quem nasceu no mesmo dia.
"""
import re
import time
import unicodedata
from collections import defaultdict
from difflib import SequenceMatcher

from coleta.cliente import Cliente
from coleta.espn import coletar_nascimento


def normalizar(nome: str | None) -> str:
    if not nome:
        return ""
    s = unicodedata.normalize("NFKD", nome)
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = re.sub(r"[^a-z ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def semelhanca(nomes_espn: list[str], nome_tm: str) -> float:
    """0 a 1: quão parecido o nome do Transfermarkt é com algum nome da ESPN."""
    tm = normalizar(nome_tm)
    if not tm:
        return 0.0
    tm_tokens = set(tm.split())
    melhor = 0.0
    for bruto in nomes_espn:
        e = normalizar(bruto)
        if not e:
            continue
        if e == tm:
            return 1.0
        e_tokens = set(e.split())
        if tm_tokens <= e_tokens or e_tokens <= tm_tokens:
            melhor = max(melhor, 0.92)
        melhor = max(melhor, SequenceMatcher(None, e, tm).ratio())
    return melhor


def ligar_clubes(con):
    """Preenche mapa_clubes para toda liga/temporada que tenha dados nas duas fontes."""
    pares = con.execute(
        "SELECT DISTINCT p.liga, p.temporada FROM partidas p WHERE p.detalhada = 1"
    ).fetchall()
    ligados = 0
    for par in pares:
        liga, temp = par["liga"], par["temporada"]
        tm_clubes = con.execute(
            "SELECT tm_club_id, nome FROM tm_clubes WHERE liga = ? AND temporada = ? AND elenco_ok = 1",
            (liga, temp)).fetchall()
        if not tm_clubes:
            continue
        # nomes normalizados de cada elenco (comparação exata = rápida)
        elencos = {c["tm_club_id"]: {normalizar(r["nome"]) for r in con.execute(
            "SELECT nome FROM tm_elenco WHERE tm_club_id = ? AND temporada = ?",
            (c["tm_club_id"], temp))} for c in tm_clubes}
        nome_tm = {c["tm_club_id"]: c["nome"] for c in tm_clubes}

        times = con.execute(
            """SELECT DISTINCT a.espn_team_id, c.nome FROM atuacoes a
               JOIN partidas p ON p.event_id = a.event_id
               LEFT JOIN clubes_espn c ON c.espn_team_id = a.espn_team_id
               WHERE p.liga = ? AND p.temporada = ?""", (liga, temp)).fetchall()
        candidatos = []
        for t in times:
            jogadores = con.execute(
                """SELECT DISTINCT j.nome, j.nome_completo FROM atuacoes a
                   JOIN partidas p ON p.event_id = a.event_id
                   JOIN jogadores_espn j ON j.espn_player_id = a.espn_player_id
                   WHERE p.liga = ? AND p.temporada = ? AND a.espn_team_id = ?""",
                (liga, temp, t["espn_team_id"])).fetchall()
            nomes_time = [{normalizar(j["nome"]), normalizar(j["nome_completo"])} for j in jogadores]
            for tm_id, elenco in elencos.items():
                comuns = sum(1 for nomes in nomes_time if nomes & elenco)
                afinidade = comuns + 3 * semelhanca([t["nome"] or ""], nome_tm[tm_id])
                candidatos.append((afinidade, t["espn_team_id"], tm_id))
        candidatos.sort(reverse=True)
        usados_espn, usados_tm = set(), set()
        for afinidade, espn_id, tm_id in candidatos:
            if espn_id in usados_espn or tm_id in usados_tm or afinidade < 3:
                continue
            usados_espn.add(espn_id)
            usados_tm.add(tm_id)
            con.execute("INSERT OR REPLACE INTO mapa_clubes VALUES (?,?,?,?)",
                        (espn_id, temp, tm_id, afinidade))
            ligados += 1
    con.commit()
    print(f"  vínculo: {ligados} clubes/temporada ligados")


def ligar_jogadores(con, cli: Cliente, max_consultas_nascimento: int = 2000,
                    limite_segundos: float | None = None):
    inicio = time.time()
    # Em quais clubes do Transfermarkt cada jogador da ESPN atuou
    linhas = con.execute(
        """SELECT DISTINCT a.espn_player_id, m.tm_club_id, p.temporada
           FROM atuacoes a
           JOIN partidas p ON p.event_id = a.event_id
           JOIN mapa_clubes m ON m.espn_team_id = a.espn_team_id AND m.temporada = p.temporada
           JOIN jogadores_espn j ON j.espn_player_id = a.espn_player_id
           WHERE j.tm_player_id IS NULL""").fetchall()
    passagens = defaultdict(set)
    for r in linhas:
        passagens[r["espn_player_id"]].add((r["tm_club_id"], r["temporada"]))

    elenco_cache = {}

    def elenco(clube, temp):
        if (clube, temp) not in elenco_cache:
            elenco_cache[(clube, temp)] = con.execute(
                "SELECT tm_player_id, nome, nascimento FROM tm_elenco WHERE tm_club_id = ? AND temporada = ?",
                (clube, temp)).fetchall()
        return elenco_cache[(clube, temp)]

    por_nome = por_nasc = consultas = 0
    for pid, clubes in passagens.items():
        j = con.execute("SELECT nome, nome_completo, nascimento, dob_consultado FROM jogadores_espn "
                        "WHERE espn_player_id = ?", (pid,)).fetchone()
        candidatos = {}
        for clube, temp in clubes:
            for c in elenco(clube, temp):
                candidatos[c["tm_player_id"]] = c
        if not candidatos:
            continue
        notas = sorted(((semelhanca([j["nome"], j["nome_completo"]], c["nome"]), tid)
                        for tid, c in candidatos.items()), reverse=True)
        melhor, segundo = notas[0], (notas[1] if len(notas) > 1 else (0, None))
        if melhor[0] >= 0.85 and melhor[0] - segundo[0] >= 0.05:
            con.execute("UPDATE jogadores_espn SET tm_player_id = ?, vinculo_metodo = 'nome' "
                        "WHERE espn_player_id = ?", (melhor[1], pid))
            por_nome += 1
            continue

        # Nome não bastou: tenta pela data de nascimento
        nasc = j["nascimento"]
        if not nasc and not j["dob_consultado"] and consultas < max_consultas_nascimento:
            if limite_segundos and time.time() - inicio > limite_segundos:
                continue
            nasc = coletar_nascimento(con, cli, pid)
            consultas += 1
        if not nasc:
            continue
        a, m, d = nasc.split("-")
        datas = {nasc, f"{a}-{d}-{m}"}  # a ESPN às vezes inverte dia e mês
        iguais = [tid for tid, c in candidatos.items() if c["nascimento"] in datas]
        if len(iguais) > 1:  # desempata pelo nome
            iguais = [max(iguais, key=lambda t: semelhanca([j["nome"], j["nome_completo"]],
                                                            candidatos[t]["nome"]))]
        if len(iguais) == 1:
            con.execute("UPDATE jogadores_espn SET tm_player_id = ?, vinculo_metodo = 'nascimento', "
                        "nascimento = ? WHERE espn_player_id = ?",
                        (iguais[0], candidatos[iguais[0]]["nascimento"], pid))
            por_nasc += 1
        if consultas and consultas % 200 == 0:
            con.commit()
    con.commit()
    print(f"  vínculo: {por_nome} jogadores ligados pelo nome, {por_nasc} pela data de nascimento "
          f"({consultas} consultas à ESPN)")
