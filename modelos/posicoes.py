"""
Grupos de posição e as métricas usadas em cada um (seção 5.2 do briefing).

Limitação da Fase 1: a fonte aberta (ESPN) não tem passes, desarmes nem xG. Por isso cada
grupo usa o que existe para TODAS as partidas das Séries A e B: gols, assistências,
finalizações, faltas sofridas, cartões, defesas e o saldo de gols do time com o jogador em campo
comparado ao saldo do time sem ele ("on/off"), que mede impacto coletivo e já desconta a força
do próprio time. Métricas ricas (passes progressivos, xG) entram quando houver fonte para elas.
"""

GRUPOS = {
    "GOL": "Goleiro",
    "ZAG": "Zagueiro",
    "LAT": "Lateral",
    "VOL": "Volante / meio-campo",
    "MEI": "Meia / armador",
    "PON": "Ponta",
    "ATA": "Centroavante",
}

# Posição do Transfermarkt (pt-BR) -> grupo
POSICAO_TM = {
    "goleiro": "GOL",
    "zagueiro": "ZAG",
    "lateral esq.": "LAT", "lateral dir.": "LAT",
    "lateral esquerdo": "LAT", "lateral direito": "LAT",
    "volante": "VOL", "meia central": "VOL",
    "meia ofensivo": "MEI", "meia esquerda": "MEI", "meia direita": "MEI",
    "ponta esquerda": "PON", "ponta direita": "PON",
    "seg. atacante": "ATA", "centroavante": "ATA", "atacante": "ATA",
    # categorias genéricas (cadastro incompleto no Transfermarkt)
    "meio campo": "VOL", "defensores": "ZAG",
}

# Posição da ESPN (abreviação) -> grupo (usado só quando não há vínculo com o Transfermarkt)
POSICAO_ESPN = {
    "G": "GOL", "GK": "GOL",
    "CD": "ZAG", "CB": "ZAG", "CD-L": "ZAG", "CD-R": "ZAG", "D": "ZAG", "SW": "ZAG",
    "LB": "LAT", "RB": "LAT", "LWB": "LAT", "RWB": "LAT",
    "DM": "VOL", "CM": "VOL", "CM-L": "VOL", "CM-R": "VOL", "M": "VOL",
    "AM": "MEI", "AM-L": "MEI", "AM-R": "MEI", "LM": "MEI", "RM": "MEI",
    "LW": "PON", "RW": "PON", "W": "PON", "LF": "PON", "RF": "PON",
    "F": "ATA", "CF": "ATA", "ST": "ATA", "CF-L": "ATA", "CF-R": "ATA", "SS": "ATA",
    "RCF": "ATA", "LCF": "ATA",
}


def grupo_da_posicao_tm(posicao) -> str | None:
    if not isinstance(posicao, str):
        return None
    return POSICAO_TM.get(posicao.strip().lower().replace("-", " "))


def grupo_da_posicao_espn(abrev) -> str | None:
    if not isinstance(abrev, str):
        return None
    return POSICAO_ESPN.get(abrev.strip().upper())


# Descrição de cada métrica: nome legível, sentido (+1 maior é melhor, -1 menor é melhor)
# e tipo de conversão entre ligas: "razao" (multiplica) ou "diferenca" (soma).
METRICAS = {
    "gols_np90":      ("Gols sem pênalti /90", +1, "razao"),
    "assist90":       ("Assistências /90", +1, "razao"),
    "ga_np90":        ("Gols s/ pên. + assist. /90", +1, "razao"),
    "final90":        ("Finalizações /90", +1, "razao"),
    "alvo90":         ("Finalizações no alvo /90", +1, "razao"),
    "pct_alvo":       ("% finalizações no alvo", +1, "razao"),
    "conversao":      ("Gols por finalização", +1, "razao"),
    "faltas_sof90":   ("Faltas sofridas /90", +1, "razao"),
    "faltas_com90":   ("Faltas cometidas /90", -1, "razao"),
    "cartoes90":      ("Cartões /90 (vermelho = 3)", -1, "razao"),
    "defesas90":      ("Defesas /90", +1, "razao"),
    "pct_defesas":    ("% de defesas", +1, "razao"),
    "gc_campo90":     ("Gols sofridos c/ ele em campo /90", -1, "razao"),
    "saldo_rel90":    ("Saldo on/off /90 (com ele − sem ele)", +1, "diferenca"),
}

# Métricas e pesos de cada grupo
METRICAS_DO_GRUPO = {
    "GOL": {"pct_defesas": 3, "gc_campo90": 2, "saldo_rel90": 1, "defesas90": 1},
    "ZAG": {"gc_campo90": 3, "saldo_rel90": 2, "cartoes90": 1, "faltas_com90": 1},
    "LAT": {"assist90": 2, "saldo_rel90": 2, "gc_campo90": 1, "final90": 1, "faltas_sof90": 1, "cartoes90": 1},
    "VOL": {"saldo_rel90": 2, "gc_campo90": 2, "faltas_sof90": 1, "ga_np90": 1, "cartoes90": 1},
    "MEI": {"ga_np90": 3, "assist90": 2, "final90": 1, "faltas_sof90": 1, "saldo_rel90": 1},
    "PON": {"ga_np90": 2, "gols_np90": 2, "alvo90": 1, "final90": 1, "faltas_sof90": 1, "saldo_rel90": 1},
    "ATA": {"gols_np90": 3, "alvo90": 2, "conversao": 1, "assist90": 1, "saldo_rel90": 1},
}
