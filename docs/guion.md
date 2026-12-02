# Guion de la defensa — JamQ

El parlante (en el proyector) muestra **lo que el público tiene que mirar**.
El celular es el control: muestra lo que digo y la predicción, y con él
avanzo y ejecuto cada paso. Este guion es el mismo texto, para estudiarlo
antes.

## Antes de empezar

```sh
bash demo.sh
```

1. En la laptop (proyector): `http://localhost:8080/?parlante=1`, en pantalla
   completa. Presiona **Empezar a sonar** una vez (el navegador necesita un
   clic para dejar sonar la música).
2. En el celular, con Tailscale activo: `http://100.79.106.48:8080/?control=1`.
3. En el celular: **Iniciar la demostración en el proyector**. En cada paso:
   lee "Qué digo", di la predicción, presiona el botón y señala en el proyector
   las tarjetas de arriba y "Lo que va pasando". Después, **Siguiente**.

Sin celular también funciona: los mismos botones están en el parlante.

El control y los botones de fallas solo responden a la laptop y a los
dispositivos de Tailscale; alguien en el mismo Wi-Fi no puede usarlos.

## Pasos

### 1. JamQ: una cola de música en 3 réplicas

**Botón:** Comprobar las réplicas

**En pantalla:**
- Arriba, cada tarjeta es un proceso distinto, con su propio puerto y su propio disco
- Una réplica es la líder (verde): ordena todos los cambios de la cola
- Las tres están en el mismo periodo: hubo una sola elección

**Qué digo:** JamQ es la cola compartida de una fiesta: cada invitado agrega, da like, salta o pausa desde su teléfono, y este navegador es el parlante. Corre en 3 réplicas (n1, n2, n3) que solo se hablan por mensajes. La cola usa Raft: un líder elegido por mayoría ordena todo. Los likes usan un G-set con gossip, porque no necesitan orden.

**Predicción (antes de presionar):** Arriba: una réplica LÍDER (verde) y dos seguidoras, todas en el mismo periodo.

### 2. Normal: agregar canciones (linearizable)

**Botón:** Agregar 4 canciones

**En pantalla:**
- Cada canción entra al log del líder y se copia a las seguidoras
- Con 2 de 3 copias hay commit, y recién ahí se responde «agregada»
- En las tarjetas, log y commit suben igual en las tres

**Qué digo:** agregar va al líder. El líder la anota en su log y la manda a las seguidoras. Cuando la mayoría (2 de 3) la tiene, hay commit, todas la aplican en el mismo orden y recién ahí responde «agregada».

**Predicción (antes de presionar):** Las canciones aparecen en la cola. En las tarjetas, log, commit y cola suben igual en las 3 réplicas.

### 3. Likes (consistencia eventual)

**Botón:** Ana y Beto dan like

**En pantalla:**
- Cualquier réplica acepta el like al instante, sin esperar al líder
- Cada 0,5 s las réplicas se pasan sus likes y los unen
- En menos de un segundo las tres tienen los mismos likes

**Qué digo:** El like no pasa por el líder: cualquier réplica lo acepta al instante y lo guarda en un G-set (quién dio like a qué). Cada medio segundo se pasan sus conjuntos por gossip y hacen la unión, que no depende del orden.

**Predicción (antes de presionar):** Responde en ~1 ms y en menos de un segundo las 3 réplicas tienen los mismos likes.

### 4. Doble salto: saltar con condición (CAS)

**Botón:** Saltar dos veces a la vez

**En pantalla:**
- Dos personas presionan saltar al mismo tiempo
- saltar(pos) solo avanza si la canción actual sigue siendo pos
- Avanza una sola canción, no dos

**Qué digo:** saltar(pos) solo avanza si la canción actual sigue siendo pos. Si dos personas saltan a la vez, el líder las ordena en el log: la primera avanza y la segunda ve que ya no está en pos y no hace nada.

**Predicción (antes de presionar):** Dos saltos al mismo tiempo, pero avanza una sola canción.

### 5. Pausa para todos (replicada)

**Botón:** Pausar dos veces a la vez

**En pantalla:**
- La pausa también pasa por el log: todos ven el mismo estado
- Pausar fija el estado, no lo alterna: dos pausas a la vez dejan la música pausada
- La música queda pausada hasta que alguien la reanude

**Qué digo:** Pausar también va por Raft, así cualquier invitado pausa y el parlante obedece. Pausar fija el estado en vez de alternarlo: si dos pausan a la vez, queda pausado; con un interruptor, la segunda la habría vuelto a prender. Después la reanudo yo con ▶.

**Predicción (antes de presionar):** Dos pausas a la vez dejan la música pausada, y sigue pausada: no se anulan entre sí.

**Después:** reanuda con ▶ (en el parlante, o "Reanudar la música para todos" en el celular).

### 6. Cae una seguidora

**Botón:** Tirar una seguidora

**En pantalla:**
- Se apaga el proceso de una seguidora
- El líder sigue teniendo mayoría: él y la otra seguidora
- No hay elección y agregar sigue funcionando

**Qué digo:** Con 3 réplicas la mayoría es 2. Si cae una seguidora, el líder sigue teniendo mayoría (él y la otra), así que la app sigue igual y no hay elección.

**Predicción (antes de presionar):** La seguidora aparece caída, el líder no cambia y agregar sigue funcionando.

### 7. La réplica vuelve y se pone al día

**Botón:** Revivir la réplica caída

**En pantalla:**
- La réplica vuelve con su disco: periodo, voto y log
- El líder le reenvía las entradas que se perdió
- Su log y su commit alcanzan a los del líder

**Qué digo:** La réplica vuelve con su disco (periodo, voto y log). Le faltan las entradas de mientras estaba caída: el líder se las reenvía (reparación del log) y ella las aplica antes de mostrarlas.

**Predicción (antes de presionar):** Vuelve como seguidora y su log y commit alcanzan a los del líder.

### 8. Cae el líder

**Botón:** Tirar el líder

**En pantalla:**
- Se apaga el proceso del líder
- Las seguidoras dejan de recibir su latido (cada 0,3 s) y una se postula
- Gana con 2 votos en un periodo mayor, y la música no se detiene
- No se pierde nada confirmado

**Qué digo:** Las seguidoras dejan de recibir el «sigo vivo» (cada 0,3 s). Al que primero se le vence su timeout al azar (1,5–3 s) se postula en un periodo nuevo; con 2 votos gana. Lo confirmado estaba en la mayoría, así que no se pierde nada.

**Predicción (antes de presionar):** ~2 s sin líder, un líder nuevo con un periodo mayor, la música sigue y agregar vuelve a funcionar.

### 9. Vuelve el líder viejo

**Botón:** Revivir el líder viejo

**En pantalla:**
- Vuelve con su disco, pero ve que hay un periodo mayor
- No intenta mandar: se vuelve seguidora
- El líder nuevo le pasa lo que se perdió

**Qué digo:** Vuelve con su disco, pero ve que ya hay un periodo mayor: no intenta mandar, se vuelve seguidora y el líder nuevo le pasa lo que se perdió.

**Predicción (antes de presionar):** Vuelve como seguidora, con el periodo nuevo, y al día.

### 10. Partición: el líder queda aislado

**Botón:** Aislar al líder

**En pantalla:**
- Se corta la red entre el líder y las otras dos; nadie se cae
- El lado de 2 elige un líder nuevo en un periodo mayor
- El lado de 1 no puede confirmar agregar: no tiene mayoría
- Los likes funcionan en los dos lados

**Qué digo:** Se corta la red: el líder queda solo y las otras dos juntas. Nadie se cayó, pero no se pueden hablar. El lado de 2 tiene mayoría: elige un líder nuevo en un periodo mayor. El líder aislado sigue creyéndose líder, pero sin mayoría no puede confirmar nada. Los likes funcionan en los dos lados.

**Predicción (antes de presionar):** Dos verdes en periodos distintos. En el lado chico agregar no responde y like sí; por el lado grande agregar funciona.

**Qué señalar:** en la tarjeta del aislado, el log sube pero el commit no (entradas sin commit).

### 11. Se une la red otra vez

**Botón:** Unir la red (heal)

**En pantalla:**
- El líder viejo ve el periodo mayor y se baja
- Lo que anotó sin commit se borra: nadie recibió «listo» por eso
- El gossip junta los likes de los dos lados: las tres réplicas quedan iguales

**Qué digo:** Al sanar, el líder viejo recibe mensajes con un periodo mayor: entiende que quedó atrás y se baja. Las entradas que anotó sin commit chocan con el log del líder nuevo y se borran; nadie recibió «listo» por ellas, así que no se pierde nada confirmado. El gossip junta los likes de los dos lados.

**Predicción (antes de presionar):** Un solo líder, y las 3 réplicas con la misma cola y los mismos likes.

### 12. Evidencia: check.py revisa todo lo que pasó

**Botón:** Correr check.py

**En pantalla:**
- Todo lo de esta demo quedó anotado: cada pedido con su hora de inicio, su hora de fin y su respuesta
- Antes de revisar, se leen los likes en cada réplica por separado
- check.py responde: ¿la cola fue como una sola copia?, ¿las réplicas terminaron iguales?, ¿hubo dos líderes a la vez?, ¿cuánto costó?

**Qué digo:** Todo lo que hicimos quedó anotado en un historial (run/web.jsonl). Antes de revisarlo, leo los likes en cada réplica por separado: es la lectura final, para ver si terminaron iguales. check.py busca un orden único que explique todas las respuestas de la cola, compara esas lecturas finales, revisa que no haya dos líderes en un periodo y mide cuánto tardó cada operación.

**Predicción (antes de presionar):** Sin violaciones: la cola encaja en un solo orden, los likes son iguales en las 3 réplicas y hubo un líder por periodo. La cola tuvo más tiempo sin respuesta que los likes.

**Qué señalar:** el resumen responde 4 preguntas. En la última línea: la cola estuvo ~5 s sin responder durante las fallas y los likes ~2 s. Abajo está la salida original de check.py, por si la piden.

### 13. Cierre: qué aguanta y qué cuesta

**Botón:** Terminar

**En pantalla:**
- Aguanta que falle 1 de las 3 réplicas: que se caiga, que quede aislada o que cambie el líder
- No se pierde nada a lo que ya se le respondió «listo»
- El precio: mientras se elige un líder nuevo (unos 2 s), la cola no acepta cambios; los likes sí

**Qué digo:** Lo que aguanta: que falle una de las tres réplicas a la vez, sea porque se cae, porque queda aislada o porque cae el líder; nunca se pierde algo que ya se confirmó. El precio de que la cola sea fuerte: mientras se elige un líder nuevo, agregar, saltar y pausar esperan unos segundos; los likes no esperan nunca. Lo que no aguanta: que una réplica vuelva con su disco borrado; ahí se pueden perder likes que solo ella tenía, y lo muestro en el escenario falla.

**Predicción:** Preguntas.

## Si preguntan: "¿de verdad son 3 instancias?"

Son 3 procesos del sistema operativo, cada uno con su puerto, su disco y su
log. Se comunican solo por HTTP: no comparten memoria ni archivos.

1. Cada tarjeta muestra su **número de proceso** y su **puerto**. El enlace del
   puerto abre el `/status` de esa réplica, que responde ella sola.
2. En la terminal:

   ```sh
   python3 cluster.py status
   ps -p "$(python3 -c "import json;print(','.join(map(str,json.load(open('run/cluster.json'))['pids'].values())))")"
   ls run/n1 run/n2 run/n3        # cada una con su disk.json y su node.log
   ```

3. "Tirar líder" mata ese proceso de verdad (el número de proceso desaparece
   del `ps`) y las otras dos siguen.

Para el enunciado alcanza con procesos locales (`cluster.py up --local`). Con
Docker, `python3 cluster.py up` corre las mismas réplicas en 3 contenedores.

## Si el profesor pide algo fuera del guion

El panel **Fallas** (abajo) funciona en cualquier momento: Tirar líder, Tirar
seguidora, Partición: aislar líder, Probar lado chico, Reparar todo y Revisar
con check.py. Cada botón muestra el comando de `chaos.py` que corrió. Si pide
la terminal, son los mismos comandos:

```sh
python3 chaos.py leader
python3 chaos.py kill leader
python3 chaos.py start n2
python3 chaos.py partition n2 / n1 n3
python3 chaos.py heal
python3 check.py run/web.jsonl
```

## Al terminar

Ctrl+C en la terminal de `demo.sh` y `python3 cluster.py down`.
