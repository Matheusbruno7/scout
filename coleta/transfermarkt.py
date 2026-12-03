"""
Coletor do Transfermarkt.

Para cada liga/temporada:
  1. lista dos clubes participantes;
  2. elenco de cada clube (página "plantel detalhado"), com posição, data de nascimento,
     altura, pé, valor de mercado na época e, na temporada atual, fim do contrato.

Atenção (seção 4 do briefing): o Transfermarkt não tem API oficial e os termos restringem
coleta automatizada. Uso aqui é pessoal, com intervalo de 3 s entre páginas e cada página
baixada uma única vez (temporadas passadas não são baixadas de novo).
"""
import re
from datetime import date

from bs4 import BeautifulSoup

from config import LIGAS, tm_saison_id
from coleta.cliente import Cliente
from dados.banco import ja_coletado, marcar_coleta

BASE = "https://www.transfermarkt.com.br"


def valor_em_euros(texto: str | None) -> float | None:
    """'€900mil' -> 900000 ; '€1,20 mi.' -> 1200000 ; '-' -> None"""
    if not texto:
        return None
    t = texto.replace("\xa0", " ").strip().lower()
    m = re.search(r"([\d.,]+)\s*(mil|mi|bi)?", t)
    if not m or "€" not in t:
        return None
    numero = float(m.group(1).replace(".", "").replace(",", "."))
    mult = {"mil": 1e3, "mi": 1e6, "bi": 1e9}.get(m.group(2), 1)
    return numero * mult


def data_iso(texto: str | None) -> str | None:
    """'31/07/1997 (26)' -> '1997-07-31'"""
    m = re.search(r"(\d{2})/(\d{2})/(\d{4})", texto or "")
    if not m:
        return None
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}"


def coletar_clubes(con, cli: Cliente, liga: str, temporada: int) -> int:
    chave = f"tm_clubes:{liga}:{temporada}"
    if ja_coletado(con, chave):
        return 0
    info = LIGAS[liga]
    url = (f"{BASE}/{info['tm_slug']}/startseite/wettbewerb/{info['tm_codigo']}"
           f"/plus/?saison_id={tm_saison_id(temporada)}")
    soup = BeautifulSoup(cli.texto(url), "lxml")
    n = 0
    for a in soup.select("table.items td.hauptlink a"):
        m = re.match(r"/([^/]+)/startseite/verein/(\d+)", a.get("href", ""))
        if not m:
            continue
        con.execute(
            "INSERT OR IGNORE INTO tm_clubes(tm_club_id, temporada, liga, nome, slug) VALUES (?,?,?,?,?)",
            (m.group(2), temporada, liga, a.get_text(strip=True), m.group(1)),
        )
        n += 1
    if n:
        marcar_coleta(con, chave)
    con.commit()
    return n


def _indices_colunas(tabela):
    nomes = [th.get_text(" ", strip=True).lower() for th in tabela.select("thead th")]

    def achar(*palavras):
        for i, nome in enumerate(nomes):
            if any(p in nome for p in palavras):
                return i
        return None

    return {
        "nascimento": achar("nasc"),
        "altura": achar("altura"),
        "pe": achar("pé"),
        "contrato": achar("contrato"),
        "valor": achar("valor de mercado"),
    }


def coletar_elenco(con, cli: Cliente, tm_club_id: str, slug: str, temporada: int) -> int:
    url = f"{BASE}/{slug}/kader/verein/{tm_club_id}/saison_id/{tm_saison_id(temporada)}/plus/1"
    temporada_atual = temporada >= date.today().year
    # Temporada atual: revalida a cada 6 dias (valor de mercado e contrato mudam)
    html = cli.texto(url, validade_horas=24 * 6 if temporada_atual else None)
    soup = BeautifulSoup(html, "lxml")
    tabela = soup.select_one("table.items")
    if tabela is None:
        return 0
    col = _indices_colunas(tabela)
    n = 0
    for tr in tabela.select(":scope > tbody > tr"):
        tds = tr.find_all("td", recursive=False)
        link = tr.select_one("td.hauptlink a[href*='/profil/spieler/']")
        if not link or len(tds) < 3:
            continue
        pid = re.search(r"/spieler/(\d+)", link["href"]).group(1)
        nome = link.get_text(strip=True)
        linhas_inline = tr.select("table.inline-table tr")
        posicao = linhas_inline[-1].get_text(strip=True) if len(linhas_inline) >= 2 else None

        def celula(chave):
            i = col.get(chave)
            return tds[i].get_text(" ", strip=True) if i is not None and i < len(tds) else None

        altura = re.search(r"(\d),(\d{2})", celula("altura") or "")
        con.execute(
            """INSERT OR REPLACE INTO tm_elenco(tm_player_id, tm_club_id, temporada, nome, posicao,
               nascimento, altura_cm, pe, valor_eur, contrato_ate) VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (pid, tm_club_id, temporada, nome, posicao, data_iso(celula("nascimento")),
             int(altura.group(1) + altura.group(2)) if altura else None,
             celula("pe") or None, valor_em_euros(celula("valor")),
             data_iso(celula("contrato"))),
        )
        n += 1
    con.execute("UPDATE tm_clubes SET elenco_ok = 1 WHERE tm_club_id = ? AND temporada = ?",
                (tm_club_id, temporada))
    con.commit()
    return n


def coletar_temporada(con, cli: Cliente, liga: str, temporada: int):
    coletar_clubes(con, cli, liga, temporada)
    atual = temporada >= date.today().year
    clubes = con.execute(
        "SELECT tm_club_id, slug FROM tm_clubes WHERE liga = ? AND temporada = ? "
        + ("" if atual else "AND elenco_ok = 0"),
        (liga, temporada),
    ).fetchall()
    total = 0
    for c in clubes:
        total += coletar_elenco(con, cli, c["tm_club_id"], c["slug"], temporada)
    if clubes:
        print(f"  Transfermarkt {liga} {temporada}: {len(clubes)} elencos, {total} jogadores")
