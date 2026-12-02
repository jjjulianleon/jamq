"""Puente entre el navegador y las réplicas.

    python3 gateway.py        # http://localhost:8080  (?parlante=1 reproduce)

El navegador no puede hablar directo con las réplicas (node.py no permite
pedidos de otra página, CORS). Este servidor sirve web/ y reenvía cada acción
con client.py. Por eso todo lo que se hace en la demo queda en
run/web.jsonl, y check.py lo puede revisar igual que un escenario.

No replica nada: si el gateway se cae, las réplicas siguen bien.

Panel de fallas (?panel=1): cada botón corre chaos.py o check.py, los mismos
comandos de la terminal. Solo responde a la misma laptop o a un dispositivo
de Tailscale: un teléfono cualquiera en el Wi-Fi no puede tirar réplicas.

Control remoto (?control=1): el teléfono avanza la demostración guiada. El
gateway guarda en qué paso va (/api/control) y el parlante lo sigue y lo
ejecuta, así el proyector muestra lo mismo que el teléfono controla.
"""
import ipaddress
import json
import threading
import time
import mimetypes
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

import chaos
import cluster
from client import Client

AQUI = Path(__file__).resolve().parent
WEB = AQUI / "web"
PUERTO = 8080
OPS = {"agregar", "saltar", "pausar", "reanudar", "ver_cola", "ver_cola_rapida", "like", "likes"}


def ruta_estatica(path):
    """Archivo de web/ que corresponde a path, o None. Nunca sale de web/."""
    p = unquote(urlsplit(path).path).lstrip("/") or "index.html"
    f = (WEB / p).resolve()
    if not f.is_relative_to(WEB.resolve()) or not f.is_file():
        return None
    return f


# Tailscale da a cada dispositivo una IP de 100.64.0.0/10.
# ponytail: confía en todo ese rango; si la red local también lo usa (CGNAT), limitar a IPs de Tailscale conocidas.
TAILSCALE = ipaddress.ip_network("100.64.0.0/10")


def confiable(ip):
    """La laptop misma o un dispositivo de la red de Tailscale."""
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return a.is_loopback or a in TAILSCALE


# Estado de la demostración guiada, compartido entre el parlante y el control.
CONTROL = {"activa": False, "paso": 0, "orden": 0, "corriendo": False, "resultado": None, "desde": 0.0}
_control = threading.Lock()


def actualizar_control(cambios):
    """Aplica un pedido del parlante o del control remoto y devuelve el estado.
    ejecutar: sube "orden" (el parlante ve el número nuevo y corre el paso).
    resultado: lo manda el parlante al terminar un paso."""
    with _control:
        if isinstance(cambios.get("activa"), bool):
            CONTROL["activa"] = cambios["activa"]
        paso = cambios.get("paso")
        if isinstance(paso, int) and 0 <= paso < 100 and paso != CONTROL["paso"]:
            CONTROL.update(paso=paso, corriendo=False, resultado=None)
        # Un doble toque no ejecuta dos veces: mientras corre se ignora (salvo
        # que lleve más de 60 s, por si el parlante se cerró a la mitad).
        if cambios.get("ejecutar") is True and (not CONTROL["corriendo"] or time.time() - CONTROL["desde"] > 60):
            CONTROL.update(orden=CONTROL["orden"] + 1, corriendo=True, resultado=None, desde=time.time())
        r = cambios.get("resultado")
        if isinstance(r, dict) and r.get("orden") == CONTROL["orden"] and isinstance(r.get("items"), list):
            CONTROL.update(corriendo=False, resultado={"orden": r["orden"], "paso": r.get("paso"), "items": r["items"][:20]})
        return dict(CONTROL)


def comandos_falla(accion, estado, red_rota=False):
    """Comandos de chaos.py para un botón del panel, o None si la acción no
    existe. estado es cluster.status(): {nodo: {role, term} o None si cayó}.
    red_rota: hay partición, delay o pause (lo que deshace heal)."""
    seguidora = next((n for n, s in estado.items() if s and s.get("role") == "follower"), None)
    caidas = [n for n, s in estado.items() if not s]
    return {
        "tirar_lider": [["kill", "leader"]],
        "tirar_seguidora": [["kill", seguidora]] if seguidora else [],
        "aislar_lider": [["partition", "leader"]],  # el líder contra las otras dos
        "reparar": ([["heal"]] if red_rota else []) + [["start", n] for n in caidas],
    }.get(accion)


def correr(*args):
    """Corre un script del starter (lista de args, sin shell) y junta su salida."""
    try:
        r = subprocess.run([sys.executable, *args], cwd=AQUI, capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        return False, "tardó más de 60 s"
    return r.returncode == 0, (r.stdout + r.stderr).strip()


def lado_chico(args):
    """Durante una partición, prueba el lado con menos réplicas: agregar ahí
    no puede tener commit (no hay mayoría) y like sí responde (G-set)."""
    grupos = chaos.faults().get("partition")
    if not grupos:
        return {"ok": False, "error": "no hay partición"}
    n = min(grupos, key=len)[0]
    c = Client("web", str(AQUI / "run" / "web.jsonl"), run_dir=str(AQUI / "run"), timeout=3)
    a = c.call("agregar", node=n, cancion=str(args.get("agregar", "c2")))
    lk = c.call("like", node=n, cancion=str(args.get("like", "c1")), usuario="lado-chico")
    return {"ok": True, "nodo": n, "agregar": a, "like": lk,
            "comandos": [f"agregar en {n}", f"like en {n}"],
            "salida": f"agregar en {n}: {'ok' if a.get('ok') else 'sin respuesta'} · like en {n}: {'ok' if lk.get('ok') else 'falló'}"}


def canciones_con_like(historial):
    """Canciones que recibieron algún like en el historial (lista de dicts)."""
    return sorted({str(h["args"].get("cancion")) for h in historial if h.get("op") == "like" and h.get("args")})


def lecturas_finales():
    """Lee los likes de cada canción en cada réplica por separado (client.final).
    Sin estas lecturas check.py no puede decir si las réplicas terminaron iguales."""
    ruta = AQUI / "run" / "web.jsonl"
    try:
        hist = [json.loads(l) for l in ruta.read_text().splitlines() if l.strip()]
    except OSError:
        return
    c = Client("web", str(ruta), run_dir=str(AQUI / "run"), timeout=5)
    for cancion in canciones_con_like(hist):
        c.final("likes", cancion=cancion)


def panel(op, args=None):
    """Respuesta de /api/check o /api/falla/ACCION."""
    if op == "falla/lado_chico":
        return lado_chico(args or {})
    if op == "check":
        lecturas_finales()
        _, salida = correr("check.py", "run/web.jsonl")
        return {"ok": True, "comandos": ["python3 check.py run/web.jsonl"], "salida": salida}
    try:
        cmds = comandos_falla(op.removeprefix("falla/"), cluster.status(cluster.load()), bool(chaos.faults()))
    except OSError:
        return {"ok": False, "error": "no hay cluster"}
    if cmds is None:
        return {"ok": False, "error": f"falla desconocida: {op}"}
    if not cmds:
        return {"ok": False, "error": "nada que reparar" if op == "falla/reparar" else "no hay una seguidora viva"}
    salidas = []
    for c in cmds:
        ok, salida = correr("chaos.py", *c)
        salidas.append(salida)
        if not ok:
            return {"ok": False, "comandos": ["python3 chaos.py " + " ".join(c)], "error": salida}
    return {"ok": True, "comandos": ["python3 chaos.py " + " ".join(c) for c in cmds], "salida": " · ".join(salidas)}


def limpiar_args(args):
    """Quita las claves que chocarían con Client.call(op, node=...): los args
    vienen del navegador y no se confía en ellos."""
    return {k: v for k, v in args.items() if k not in ("op", "node")}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _enviar(self, code, body, tipo="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/api/control":
            with _control:
                return self._enviar(200, dict(CONTROL))
        if self.path == "/api/status":
            try:
                c = cluster.load()
                # procesos: pid y puerto de cada réplica, para mostrar que son 3 programas aparte.
                procesos = {n: {"pid": c.get("pids", {}).get(n), "puerto": int(u.rsplit(":", 1)[1])}
                            for n, u in c["host_nodes"].items()}
                return self._enviar(200, {"nodos": cluster.status(c), "particion": chaos.faults().get("partition"),
                                          "procesos": procesos})
            except OSError:
                return self._enviar(503, {"error": "no hay cluster: python3 cluster.py up --local"})
        f = ruta_estatica(self.path)
        if not f:
            return self._enviar(404, {"error": "no existe"})
        self._enviar(200, f.read_bytes(), mimetypes.guess_type(f.name)[0] or "application/octet-stream")

    def do_POST(self):
        op = self.path.removeprefix("/api/")
        try:
            args = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            if not isinstance(args, dict):
                raise ValueError
        except ValueError:
            return self._enviar(400, {"error": "JSON inválido"})
        if op == "check" or op.startswith("falla/") or op == "control":
            if not confiable(self.client_address[0]):
                return self._enviar(403, {"ok": False, "error": "solo desde la laptop o por Tailscale"})
            if op == "control":
                return self._enviar(200, actualizar_control(args))
            return self._enviar(200, panel(op, args))
        if op not in OPS:
            return self._enviar(404, {"error": f"operación desconocida: {op}"})
        try:
            # Un Client por pedido: `cluster.py up` regenera run/ y los puertos.
            c = Client("web", str(AQUI / "run" / "web.jsonl"), run_dir=str(AQUI / "run"), timeout=5)
        except OSError:
            return self._enviar(503, {"ok": False, "error": "no hay cluster"})
        self._enviar(200, c.call(op, **limpiar_args(args)))


if __name__ == "__main__":
    puerto = int(sys.argv[1]) if len(sys.argv) > 1 else PUERTO
    print(f"JamQ en http://localhost:{puerto}  (parlante: http://localhost:{puerto}/?parlante=1)")
    ThreadingHTTPServer(("0.0.0.0", puerto), Handler).serve_forever()
