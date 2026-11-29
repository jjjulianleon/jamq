"""Ensayo de la defensa: los pasos del enunciado, con predicción y verificación.

    python3 scenarios/defensa.py          # se detiene en cada paso (Enter para seguir)
    python3 scenarios/defensa.py --auto   # corre todo seguido, como un test
    python3 scenarios/defensa.py --video  # seguido, con pausas para leer (grabar un video)

Levanta un cluster nuevo de 3 réplicas. Si el gateway está corriendo
(python3 gateway.py), abre http://localhost:8080/?parlante=1 y mira cada paso
en vivo. En cada paso imprime QUÉ ESPERO (lo que dice la tabla de operaciones),
provoca la falla con chaos.py y muestra QUÉ PASÓ, marcado con ✓ o ✗.
Al final corre check.py sobre todo el ensayo. Devuelve 1 si algo no se cumplió.
"""
import statistics
import subprocess
import sys
import threading
import time

from comun import RAIZ, chaos, cluster, esperar_lider, nuevo_cliente

VIDEO = "--video" in sys.argv  # sin Enter, pero con pausas para que se alcance a leer
AUTO = "--auto" in sys.argv or VIDEO
RESULTADOS = []
NODOS = ["n1", "n2", "n3"]
CATALOGO = [f"c{i}" for i in range(1, 8)]  # canciones reales del catálogo (se ven bien en la página)


def del_catalogo(i):
    return CATALOGO[i % len(CATALOGO)]


def titulo(texto):
    print(f"\n{'=' * 70}\n{texto}\n{'=' * 70}", flush=True)
    if VIDEO:
        time.sleep(1.5)


def espero(texto):
    print(f"\n  QUÉ ESPERO: {texto}", flush=True)
    if VIDEO:
        time.sleep(5)
    elif not AUTO:
        input("  [Enter para ejecutar] ")


def verifico(nombre, ok, detalle=""):
    RESULTADOS.append((nombre, ok))
    print(f"  {'✓' if ok else '✗'} {nombre}{(' — ' + detalle) if detalle else ''}", flush=True)
    if VIDEO:
        time.sleep(1.5)


def comando(*args):
    print(f"  $ python3 chaos.py {' '.join(args)}", flush=True)
    chaos.main(list(args))


def estado():
    s = cluster.status(cluster.load())
    return {n: (f"{v['role']} p{v['term']}" if v else "caída") for n, v in s.items()}


def lider_distinto_de(viejo, timeout=15):
    """Espera un líder que no sea `viejo` (chaos.leader elige el de periodo más alto)."""
    fin = time.time() + timeout
    while time.time() < fin:
        n = chaos.leader(cluster.load())
        if n and n != viejo:
            return n
        time.sleep(0.3)
    return None


def latencia_ms(cliente, nodo, n=5):
    tiempos = []
    for i in range(n):
        t = time.time()
        cliente.call("agregar", node=nodo, cancion=del_catalogo(i))
        tiempos.append((time.time() - t) * 1000)
    return statistics.median(tiempos)


# ------------------------------------------------------------------ paso 0
titulo("PASO 0 · Levantar la app (lo que haces al llegar)")
subprocess.run([sys.executable, str(RAIZ / "cluster.py"), "up", "--local"], check=True, cwd=RAIZ)
lider = esperar_lider()
c = nuevo_cliente("c1", "defensa")
for cancion in ["c1", "c2", "c3"]:
    c.call("agregar", cancion=cancion)
c.call("like", cancion="c1", usuario="ana")
print("  réplicas:", estado())
print("  cola:", c.call("ver_cola").get("result"))

# ------------------------------------------------------------------ paso 1
titulo("PASO 1a · El profesor apaga el líder mientras dos clientes escriben")
espero("otra réplica gana una elección con un periodo MAYOR (~2-3 s); ninguna canción "
       "confirmada se pierde; las escrituras se detienen mientras no hay líder.")
periodo_viejo = cluster.status(cluster.load())[lider]["term"]
confirmadas = []  # (posición que confirmó el líder, canción pedida)


def escribir(nombre, desde):
    cli = nuevo_cliente(nombre, "defensa")
    for i in range(5):
        pedida = del_catalogo(desde + i)
        r = cli.call("agregar", cancion=pedida)
        if r.get("ok"):
            confirmadas.append((r["result"], pedida))
        time.sleep(0.3)


hilos = [threading.Thread(target=escribir, args=(n, k)) for n, k in (("c2", 3), ("c3", 5))]
for h in hilos:
    h.start()
time.sleep(1)
comando("kill", "leader")
for h in hilos:
    h.join()
nuevo = lider_distinto_de(lider)
nuevo_periodo = cluster.status(cluster.load())[nuevo]["term"] if nuevo else None
cola = c.call("ver_cola").get("result")["cola"]
# Perdida = en la posición que el líder confirmó ya no está la canción pedida.
perdidas = [(pos, s) for pos, s in confirmadas if pos >= len(cola) or cola[pos] != s]
print("  réplicas:", estado())
verifico("hay un líder nuevo con periodo mayor", bool(nuevo) and nuevo_periodo > periodo_viejo,
         f"{lider} p{periodo_viejo} → {nuevo} p{nuevo_periodo}")
verifico("ninguna canción confirmada se perdió", not perdidas, f"{len(confirmadas)} confirmadas, perdidas: {perdidas or 0}")

titulo("PASO 1b · El líder viejo vuelve")
espero(f"{lider} vuelve como follower del periodo actual y se pone al día con el log.")
comando("start", lider)
time.sleep(3)
local = c.call("ver_cola_rapida", node=lider).get("result")
print("  réplicas:", estado())
verifico(f"{lider} es follower", estado()[lider].startswith("follower"))
verifico(f"{lider} tiene la misma cola que el líder", local and local["cola"] == cola, f"{len(cola)} canciones")

# ------------------------------------------------------------------ paso 2
lider = esperar_lider()
otros = [n for n in NODOS if n != lider]
titulo(f"PASO 2 · Partición: {lider} (líder) queda solo contra {' '.join(otros)}")
espero(f"del lado de {lider} (1 réplica, sin mayoría) agregar NO se confirma; del lado de "
       f"{otros[0]} y {otros[1]} se elige un líder nuevo y agregar funciona. Los likes "
       "funcionan en los DOS lados y al sanar la red se juntan.")
comando("partition", lider, "/", *otros)
nuevo = lider_distinto_de(lider)
corto = nuevo_cliente("c4", "defensa", timeout=6)
antes = len(c.call("ver_cola", node=otros[0]).get("result")["cola"])
r_min = corto.call("agregar", node=lider, cancion="c5")
r_may = c.call("agregar", node=otros[0], cancion="c6")
l_min = c.call("like", node=lider, cancion="c2", usuario="lado_min")
l_may = c.call("like", node=otros[0], cancion="c2", usuario="lado_may")
print("  réplicas:", estado())
verifico(f"agregar en {lider} (minoría) no se confirma", not r_min.get("ok"), r_min.get("error", ""))
verifico(f"agregar en {otros[0]} (mayoría) funciona", bool(r_may.get("ok")), f"nuevo líder: {nuevo}")
verifico("like funciona en los dos lados", bool(l_min.get("ok")) and bool(l_may.get("ok")))
comando("heal")
time.sleep(3)
c.final("likes", cancion="c1")  # para que check.py revise también los likes de c1
finales = {n: r.get("result") for n, r in c.final("likes", cancion="c2").items()}
colas = {n: c.call("ver_cola_rapida", node=n).get("result") for n in NODOS}
verifico("al sanar, los likes convergen en las 3 réplicas", len(set(finales.values())) == 1 and 2 in finales.values(),
         str(finales))
verifico("al sanar, las 3 réplicas tienen la misma cola", len({str(v) for v in colas.values()}) == 1)
verifico("la canción del lado minoritario no quedó en la cola", len(colas[otros[0]]["cola"]) == antes + 1,
         f"{antes} → {len(colas[otros[0]]['cola'])} canciones (solo entró la del lado mayoritario)")

# ------------------------------------------------------------------ paso 3
lider = esperar_lider()
seguidor = next(n for n in NODOS if n != lider)
titulo(f"PASO 3a · Réplica lenta: delay de 300 ms en un follower ({seguidor})")
espero("casi nada cambia: el líder confirma con la otra réplica (líder + 1 = mayoría) y no "
       "espera a la lenta.")
base = latencia_ms(c, lider)
comando("delay", seguidor, "300")
con_delay = latencia_ms(c, lider)
verifico("agregar sigue rápido con un follower lento", con_delay < base + 150, f"{base:.0f} ms → {con_delay:.0f} ms")
comando("heal")

titulo(f"PASO 3b · Réplica lenta: delay de 300 ms en el LÍDER ({lider})")
espero("agregar sube a cientos de ms (cada mensaje del líder sale tarde), pero NO hay "
       "elección nueva: el heartbeat llega tarde, no deja de llegar, y 300 ms < timeout 1.5 s.")
periodo = cluster.status(cluster.load())[lider]["term"]
comando("delay", lider, "300")
lento = latencia_ms(c, lider)
time.sleep(2)
sigue = cluster.status(cluster.load())[lider]
# chaos.py aplica el delay con ±20% (240-360 ms): umbral holgado para que no falle al azar.
verifico("agregar se vuelve lento (cientos de ms)", lento > 200, f"{base:.0f} ms → {lento:.0f} ms")
verifico("no hubo elección (mismo líder y periodo)", sigue and sigue["role"] == "leader" and sigue["term"] == periodo,
         f"{lider} p{periodo}")
comando("heal")

titulo(f"PASO 3c · Una réplica vuelve SIN estado (kill {seguidor} + start --empty)")
espero(f"{seguidor} vuelve con el disco vacío; el líder le reenvía el log completo y el gossip "
       "le devuelve los likes que tienen las otras. Queda igual que las demás (dentro del modelo, "
       "porque nada existía solo en su disco).")
comando("kill", seguidor)
c.call("agregar", cancion="c4")
comando("start", seguidor, "--empty")
time.sleep(4)
suya = c.call("ver_cola_rapida", node=seguidor).get("result")
del_lider = c.call("ver_cola").get("result")
verifico(f"{seguidor} recuperó la cola completa", suya == del_lider, f"{len(del_lider['cola'])} canciones")
lk = {n: c.call("likes", node=n, cancion="c2").get("result") for n in NODOS}
verifico(f"{seguidor} recuperó los likes por gossip", len(set(lk.values())) == 1, str(lk))

# ------------------------------------------------------------------ paso 4
titulo("PASO 4 · Qué afirma la evidencia: check.py sobre todo el ensayo")
espero("sin violaciones: la cola es linearizable, los likes convergen y nunca hubo dos líderes "
       "en el mismo periodo.")
salida = subprocess.run([sys.executable, str(RAIZ / "check.py"), str(RAIZ / "run" / "defensa.jsonl")],
                        capture_output=True, text=True, cwd=RAIZ)
print("  " + salida.stdout.replace("\n", "\n  "))
verifico("check.py: sin violaciones", salida.returncode == 0)

# ------------------------------------------------------------------ paso 5
titulo("PASO 5 · Un caso fuera del modelo que rompe la garantía")
espero("una réplica aislada recibe un like, se cae ANTES del gossip y vuelve sin disco: ese "
       "like confirmado se pierde. check.py debe marcar NO CONVERGE. Supuesto que rompe: "
       "las réplicas vuelven con su disco (crash-recovery con disco).")
lider = esperar_lider()
aislada = next(n for n in NODOS if n != lider)
otras = [n for n in NODOS if n != aislada]
f = nuevo_cliente("c5", "fuera_del_modelo")
comando("partition", aislada, "/", *otras)
f.call("like", node=aislada, cancion="c9", usuario="solo_ella")
comando("kill", aislada)
comando("heal")
comando("start", aislada, "--empty")
time.sleep(3)
print("  likes de c9:", {n: r.get("result") for n, r in f.final("likes", cancion="c9").items()})
salida = subprocess.run([sys.executable, str(RAIZ / "check.py"), str(RAIZ / "run" / "fuera_del_modelo.jsonl")],
                        capture_output=True, text=True, cwd=RAIZ)
print("  " + "\n  ".join(l for l in salida.stdout.splitlines() if "objeto" in l or "Resultado" in l))
verifico("check.py detecta la violación (esperada, fuera del modelo)", salida.returncode == 1)

# ------------------------------------------------------------------ resumen
titulo("RESUMEN")
for nombre, ok in RESULTADOS:
    print(f"  {'✓' if ok else '✗'} {nombre}")
fallas = sum(not ok for _, ok in RESULTADOS)
print(f"\n  {len(RESULTADOS) - fallas}/{len(RESULTADOS)} verificaciones OK. El cluster sigue arriba; "
      "apágalo con: python3 cluster.py down")
if VIDEO:
    time.sleep(8)  # que el resumen quede en pantalla
sys.exit(1 if fallas else 0)
