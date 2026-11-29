"""Abre o painel numa janela própria de aplicativo (sem abas nem barra de endereço), usando o Edge ou o Chrome que já
existem no computador (modo --app). Sem nenhum dos dois, quem chama volta ao navegador padrão. Não instala nada."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable, List, Optional

from . import config


def _navegadores() -> List[str]:
    achar: List[str] = []
    if sys.platform == "win32":
        for var in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
            base = os.environ.get(var)
            if base:
                achar += [os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"),
                          os.path.join(base, "Google", "Chrome", "Application", "chrome.exe")]
    elif sys.platform == "darwin":
        achar += ["/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"]
    else:
        achar += [shutil.which(n) or "" for n in ("microsoft-edge", "google-chrome", "chromium", "chromium-browser")]
    return [p for p in achar if p and os.path.isfile(p)]


def _ativo() -> bool:
    return os.environ.get("LI_JANELA") != "0" and bool(config.carregar().get("janela_app", True))


def nativa_disponivel() -> bool:
    """Janela nativa WebView2 (pywebview) disponível neste ambiente (Windows)."""
    if sys.platform != "win32" or not _ativo():
        return False
    try:
        import webview  # noqa: F401
        return True
    except Exception:
        return False


def _motor_webview2() -> bool:
    """O pywebview no Windows usa o WebView2 (Edge) e, sem ele, cai no motor do Internet Explorer (mshtml), onde a
    interface não funciona. Só abrimos a janela nativa com o WebView2; sem ele, vale o Edge/Chrome --app ou o navegador."""
    try:
        from webview.platforms import winforms   # carrega o .NET e detecta o WebView2 instalado
        return getattr(winforms, "renderer", "") == "edgechromium"
    except Exception:
        return False


def executar_nativa(url: str, titulo: str = "Local AI 4 You") -> bool:
    """Abre a interface em uma janela nativa própria (WebView2, sem barra de navegador). Bloqueia até fechar.
    Devolve False (sem abrir nada) se não der: quem chama abre pelo Edge/Chrome --app ou pelo navegador."""
    if not nativa_disponivel() or not _motor_webview2():
        return False
    try:
        import webview
        pasta_sessao = Path(config.GRAVAVEL) / "webview"
        pasta_sessao.mkdir(parents=True, exist_ok=True)
        icone = config.WEB / "icone.ico"
        webview.create_window(titulo, url, width=1360, height=880, min_size=(900, 620))
        kwargs = {"private_mode": False, "storage_path": str(pasta_sessao)}
        if icone.is_file():
            kwargs["icon"] = str(icone)
        try:
            webview.start(**kwargs)
        except TypeError:
            kwargs.pop("icon", None)
            webview.start(**kwargs)
        return True
    except Exception:
        return False


def disponivel() -> Optional[str]:
    if not _ativo():
        return None
    achados = _navegadores()
    return achados[0] if achados else None


def abrir(url: str, ao_fechar: Optional[Callable[[], None]] = None) -> bool:
    """Abre a janela do app via Edge/Chrome (--app). `ao_fechar` roda quando a janela é fechada (se o navegador ficou
    aberto por mais de alguns segundos: se ele só repassa o pedido a uma janela já existente e sai na hora, não encerramos nada)."""
    exe = disponivel()
    if not exe:
        return False
    perfil = Path(config.GRAVAVEL) / "janela"        # perfil só do app: janela separada, sem misturar com o navegador da pessoa
    try:
        perfil.mkdir(parents=True, exist_ok=True)
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.Popen([exe, f"--app={url}", f"--user-data-dir={perfil}", "--no-first-run", "--no-default-browser-check",
                                 "--window-size=1360,880"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
    except OSError:
        return False
    inicio = time.time()

    def esperar():
        proc.wait()
        if ao_fechar and time.time() - inicio > 8:
            ao_fechar()
    threading.Thread(target=esperar, daemon=True).start()
    return True
