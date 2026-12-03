"""
Cliente HTTP "educado" usado por todos os coletores.

- Espera um intervalo mínimo entre requisições ao mesmo site (config.INTERVALO_SEGUNDOS).
- Tenta de novo, com espera crescente, quando o site responde 429 (muitas requisições) ou 5xx.
- Guarda as respostas em cache no disco (opcional), para não baixar a mesma página duas vezes.
- Se o site BLOQUEAR (403), para e avisa: o robô não tenta driblar bloqueios.
"""
import hashlib
import time
from urllib.parse import urlparse

import requests

from config import INTERVALO_PADRAO, INTERVALO_SEGUNDOS, PASTA_CACHE, USER_AGENT


class SiteBloqueou(Exception):
    """O site recusou o acesso automatizado (HTTP 403)."""


class Cliente:
    def __init__(self, usar_cache: bool = True):
        self.sessao = requests.Session()
        self.sessao.headers.update({
            "User-Agent": USER_AGENT,
            "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
        })
        self.usar_cache = usar_cache
        self._ultimo_acesso: dict[str, float] = {}
        self.requisicoes = 0

    # ---------------- cache em disco ----------------
    def _arquivo_cache(self, url: str):
        nome = hashlib.sha1(url.encode("utf-8")).hexdigest()
        return PASTA_CACHE / nome[:2] / f"{nome}.txt"

    def _ler_cache(self, url: str, validade_horas: float | None):
        arq = self._arquivo_cache(url)
        if not arq.exists():
            return None
        if validade_horas is not None:
            idade_h = (time.time() - arq.stat().st_mtime) / 3600
            if idade_h > validade_horas:
                return None
        return arq.read_text(encoding="utf-8")

    def _gravar_cache(self, url: str, texto: str):
        arq = self._arquivo_cache(url)
        arq.parent.mkdir(parents=True, exist_ok=True)
        arq.write_text(texto, encoding="utf-8")

    # ---------------- espera entre requisições ----------------
    def _esperar_vez(self, host: str):
        intervalo = INTERVALO_SEGUNDOS.get(host, INTERVALO_PADRAO)
        passado = time.time() - self._ultimo_acesso.get(host, 0)
        if passado < intervalo:
            time.sleep(intervalo - passado)
        self._ultimo_acesso[host] = time.time()

    # ---------------- requisição principal ----------------
    def texto(self, url: str, validade_horas: float | None = None, tentativas: int = 4,
              cache: bool = True) -> str:
        """Baixa uma URL e devolve o texto.
        validade_horas=None => o cache vale para sempre.
        cache=False => não lê nem grava cache (usado para páginas grandes que já vão para o banco)."""
        usar = self.usar_cache and cache
        if usar:
            em_cache = self._ler_cache(url, validade_horas)
            if em_cache is not None:
                return em_cache

        host = urlparse(url).netloc
        espera = 5.0
        for tentativa in range(1, tentativas + 1):
            self._esperar_vez(host)
            try:
                r = self.sessao.get(url, timeout=40)
            except requests.RequestException as erro:
                if tentativa == tentativas:
                    raise
                print(f"    rede falhou ({erro.__class__.__name__}), tentando de novo em {espera:.0f}s")
                time.sleep(espera)
                espera *= 2
                continue
            self.requisicoes += 1
            if r.status_code == 200:
                if usar:
                    self._gravar_cache(url, r.text)
                return r.text
            if r.status_code in (429, 500, 502, 503, 504) and tentativa < tentativas:
                print(f"    {host} respondeu {r.status_code}, aguardando {espera:.0f}s")
                time.sleep(espera)
                espera *= 2
                continue
            # 403 = recusado; 202/401/405 = desafio anti-robô; 429 persistente = limitado.
            # Em todos esses casos o robô respeita o bloqueio e não insiste.
            if r.status_code in (202, 401, 403, 405, 429):
                raise SiteBloqueou(f"{host} recusou o acesso automatizado (HTTP {r.status_code})")
            r.raise_for_status()
            raise RuntimeError(f"{host} respondeu HTTP {r.status_code} em {url}")
        raise RuntimeError(f"não foi possível baixar {url}")

    def json(self, url: str, validade_horas: float | None = None, cache: bool = True):
        import json as _json
        return _json.loads(self.texto(url, validade_horas, cache=cache))
