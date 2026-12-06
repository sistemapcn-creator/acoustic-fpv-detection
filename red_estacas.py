"""Simulacion de una red de estacas con microfono enlazadas por radio (tipo LoRa).

Un dron vuela en linea recta hacia el centro de la posicion. Cada estaca "oye"
su propia version del sonido (mas debil y retrasada cuanto mas lejos, con efecto
Doppler y con su propio ruido), ejecuta el mismo detector de detector.py y, si
da alarma, envia un mensaje corto al receptor central.

Uso:
    python red_estacas.py
    python red_estacas.py --estacas 12 --radio 500 --rumbo 200 --velocidad 40

Todo es simulado: el alcance acustico real depende del dron, el viento y el
terreno, y aqui se fija con --alcance.
"""
import argparse

import numpy as np

import detector as d

C = 343.0             # velocidad del sonido, m/s
RETARDO_RADIO = 0.06  # s que tarda un mensaje corto en modo rapido
PERDIDA_RADIO = 0.05  # fraccion de mensajes que no llegan
REPETIR = 1.0         # s entre mensajes mientras la estaca sigue en alarma


def oido_en(punto, pos_dron, fuente, alcance, rng):
    """Sonido que llega a un punto: retraso variable (Doppler), atenuacion y ruido."""
    t = np.arange(len(pos_dron)) / d.SR
    dist = np.maximum(5.0, np.hypot(*(pos_dron - punto).T))
    emitido = np.interp(t - dist / C, t, fuente, left=0.0)
    # alcance = distancia a la que el dron suena igual de fuerte que el ruido de fondo
    return emitido * (alcance / dist) + d._ruido(len(t), rng)


def alarmas(audio):
    """Lista de (tiempo, nivel de armonicos, tendencia) de cada ventana en alarma."""
    det = d.Detector()
    out = []
    for i in range(0, len(audio) - d.FRAME + 1, d.HOP):
        r = det.paso(audio[i : i + d.FRAME])
        if r["alarma"]:
            nivel = det.niveles[-1][1] if det.niveles else 0.0
            out.append(((i + d.FRAME) / d.SR, nivel, r["tendencia"]))
    return out


def mensajes(eventos, rng):
    """Momentos en que la estaca transmite: al empezar la alarma y cada REPETIR s."""
    ultimo = -1e9
    for t, nivel, tend in eventos:
        if t - ultimo >= REPETIR:
            ultimo = t
            if rng.random() >= PERDIDA_RADIO:
                yield t + RETARDO_RADIO, nivel, tend


def simular(n, radio, rumbo, velocidad, alcance, semilla, salida=900.0):
    rng = np.random.default_rng(semilla)
    dur = salida / velocidad
    t = np.arange(int(dur * d.SR)) / d.SR
    u = np.array([np.cos(np.radians(rumbo)), np.sin(np.radians(rumbo))])
    pos_dron = np.outer(salida - velocidad * t, u)      # llega al centro al final
    fuente = d.sint_dron(dur, rng)

    ang = np.radians(np.arange(n) * 360 / n)
    estacas = radio * np.stack([np.cos(ang), np.sin(ang)], axis=1)

    recibidos = []   # (t_recepcion, estaca, nivel, tendencia)
    for j, p in enumerate(estacas):
        if np.hypot(*(pos_dron - p).T).min() > 2.5 * alcance:
            continue   # demasiado lejos de la ruta: no se simula, no oiria nada
        ev = alarmas(oido_en(p, pos_dron, fuente, alcance, rng))
        recibidos += [(tr, j, nv, td) for tr, nv, td in mensajes(ev, rng)]
    recibidos.sort()

    centro = alarmas(oido_en(np.zeros(2), pos_dron, fuente, alcance, rng))
    return {"dur": dur, "estacas": estacas, "recibidos": recibidos, "u": u,
            "t_centro": centro[0][0] if centro else None}


def rumbo_estimado(res):
    """Centro de las estacas que avisaron en los 2 primeros segundos, pesado por nivel."""
    rec = res["recibidos"]
    t0 = rec[0][0]
    pesos = {}
    for tr, j, nivel, _ in rec:
        if tr <= t0 + 2:
            pesos[j] = max(pesos.get(j, 0), 10 ** (nivel / 20))
    c = sum(w * res["estacas"][j] for j, w in pesos.items()) / sum(pesos.values())
    return float(np.degrees(np.arctan2(c[1], c[0])) % 360)


def informe(res, radio, rumbo, velocidad):
    dur, rec = res["dur"], res["recibidos"]
    print(f"El dron sale a 900 m, rumbo {rumbo:.0f} grados, y llega al centro en {dur:.1f} s.\n")
    if not rec:
        print("Ninguna estaca dio la alarma.")
        return
    print("  t (s)  estaca  dist. dron (m)  mensaje")
    vistos, confirmada = {}, None
    for tr, j, nivel, tend in rec:
        dist = 900 - velocidad * tr
        nota = "primera alerta" if not vistos else ""
        if j not in vistos and vistos and confirmada is None:
            confirmada, nota = tr, "CONFIRMADA por segunda estaca"
        vistos.setdefault(j, tr)
        if tend is not None and abs(tend) >= d.TENDENCIA_DB:
            nota += ("  " if nota else "") + ("se acerca" if tend > 0 else "se aleja")
        print(f"  {tr:5.2f}  {j:>6}  {dist:14.0f}  {nota}")

    t0 = rec[0][0]
    est = rumbo_estimado(res)
    error = abs((est - rumbo + 180) % 360 - 180)

    print(f"\nPrimera alerta de la red:   {dur - t0:5.1f} s antes de la llegada")
    if confirmada:
        print(f"Alerta confirmada:          {dur - confirmada:5.1f} s antes de la llegada")
    if res["t_centro"] is not None:
        print(f"Un solo detector en el centro: {dur - res['t_centro']:4.1f} s antes de la llegada")
    else:
        print("Un solo detector en el centro: no llego a dar la alarma")
    print(f"Rumbo estimado por la red:  {est:5.0f} grados (real {rumbo:.0f}, error {error:.0f})")


def main():
    ap = argparse.ArgumentParser(description="Simulacion de red de estacas acusticas")
    ap.add_argument("--estacas", type=int, default=16)
    ap.add_argument("--radio", type=float, default=400.0, help="radio del anillo, m")
    ap.add_argument("--rumbo", type=float, default=30.0, help="direccion desde la que llega el dron, grados")
    ap.add_argument("--velocidad", type=float, default=35.0, help="m/s")
    ap.add_argument("--alcance", type=float, default=80.0,
                    help="distancia (m) a la que el dron iguala al ruido de fondo")
    ap.add_argument("--semilla", type=int, default=1)
    a = ap.parse_args()
    print(f"Red de {a.estacas} estacas en anillo de {a.radio:.0f} m "
          f"(una cada {2 * np.pi * a.radio / a.estacas:.0f} m).")
    informe(simular(a.estacas, a.radio, a.rumbo, a.velocidad, a.alcance, a.semilla),
            a.radio, a.rumbo, a.velocidad)


if __name__ == "__main__":
    main()
