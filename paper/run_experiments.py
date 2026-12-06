"""Ejecuta los experimentos del paper y guarda las mediciones en resultados.json.

Uso (desde la carpeta detector-drones):  python paper/experimentos.py
Tarda varios minutos. Todo sale de detector.py y red_estacas.py, sin cifras a mano.
"""
import json
import os
import sys
from collections import deque

import numpy as np

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))
import detector as d          # noqa: E402
import red_estacas as red     # noqa: E402


def fraccion(x):
    """(fraccion, alarmas, ventanas) con el detector completo."""
    r = [v["alarma"] for _, v in d.recorrer(x)]
    return float(np.mean(r)), int(np.sum(r)), len(r)


def fraccion_aislada(x):
    """Fraccion en alarma usando cada ventana por separado (sin seguimiento ni promedio)."""
    votos, r = deque(maxlen=d.VOTOS[1]), []
    for i in range(0, len(x) - d.FRAME + 1, d.HOP):
        votos.append(d.analizar(x[i : i + d.FRAME])[2])
        r.append(sum(votos) >= d.VOTOS[0])
    return float(np.mean(r))


def main():
    res = {}

    # 1. Sensibilidad frente al ruido (dron sintetico, 3 repeticiones de 10 s)
    curva = []
    for snr in np.arange(-15, 10.1, 2.5):
        a, s = [], []
        for semilla in range(3):
            rng = np.random.default_rng(100 + semilla)
            x = d.mezclar(d.sint_dron(10, rng), rng, snr)
            a.append(fraccion_aislada(x))
            s.append(fraccion(x)[0])
        curva.append({"snr": float(snr), "aislada": float(np.mean(a)), "seguimiento": float(np.mean(s))})
        print("snr", curva[-1], flush=True)
    res["curva_snr"] = curva

    # 2. Falsas alarmas con sonidos que no son dron
    rng = np.random.default_rng(3)
    _, al, n = fraccion(d._ruido(600 * d.SR, rng))
    falsas = {"ruido": {"alarmas": al, "ventanas": n}}
    for nombre, f in (("voz", d.sint_voz), ("moto", d.sint_moto), ("tono", d.sint_tono)):
        tot = [fraccion(d.mezclar(f(60, rng), rng, snr)) for snr in (40, 20, 0)]
        falsas[nombre] = {"alarmas": sum(t[1] for t in tot), "ventanas": sum(t[2] for t in tot)}
    res["falsas"] = falsas
    print("falsas", falsas, flush=True)

    # 3. Grabacion real (12 s de audio de un dron FPV capturado de la salida del PC)
    ruta = os.path.join(AQUI, "captura_real.npy")
    if os.path.exists(ruta):
        x = np.load(ruta).astype(float)
        r = list(d.recorrer(x))
        f0s = [v["f0"] for _, v in r if v["alarma"]]
        mi = max(range(0, len(x) - d.FRAME, d.HOP), key=lambda i: d.analizar(x[i : i + d.FRAME])[0])
        trozo = x[mi : mi + d.FRAME]
        res["real"] = {
            "ventanas": len(r), "alarmas": int(sum(v["alarma"] for _, v in r)),
            "primer_aviso": float(next(t for t, v in r if v["alarma"])),
            "f0_min": float(min(f0s)), "f0_max": float(max(f0s)),
            "f0": float(d.analizar(trozo)[1]), "puntos": float(d.analizar(trozo)[0]),
            "hz_por_bin": d.SR / d.NFFT,
            "espectro": [round(float(v), 1) for v in d.espectro(trozo)[: int(4000 / (d.SR / d.NFFT))]],
        }
        print("real", {k: v for k, v in res["real"].items() if k != "espectro"}, flush=True)

    # 4. Rumbo con 4 microfonos simulados, SNR +5 dB
    rng = np.random.default_rng(7)
    s = d.sint_dron(2, rng)
    esp, f = np.fft.rfft(s), np.fft.rfftfreq(len(s), 1 / d.SR)
    try:
        pos = d.RADIO_MIC * np.array([[1, 0], [-1, 0], [0, 1], [0, -1]])   # E, O, N, S
        rumbos = []
        for real in range(0, 360, 30):
            u = np.array([np.cos(np.radians(real)), np.sin(np.radians(real))])
            ch = [d.mezclar(np.fft.irfft(esp * np.exp(2j * np.pi * f * (p @ u) / d.C_SONIDO), len(s)), rng, 5)
                  for p in pos]
            est = float(d.rumbo(np.stack(ch, axis=1)[: d.FRAME]))
            rumbos.append({"real": real, "estimado": est, "error": abs((est - real + 180) % 360 - 180)})
        res["rumbo"] = rumbos
        print("rumbo", rumbos, flush=True)
    except Exception as e:  # la geometria de microfonos es interna de detector.py
        print("rumbo no medido:", e, flush=True)

    # 5. Red de estacas: 16 en anillo de 400 m, varias direcciones y velocidades
    runs = []
    for vel in (25.0, 35.0, 45.0):
        for k, rumbo in enumerate((10.0, 78.0, 141.25, 200.0, 263.0, 326.25)):
            r = red.simular(16, 400.0, rumbo, vel, 80.0, 10 + k)
            fila = {"rumbo": rumbo, "velocidad": vel, "aviso_red": None, "aviso_centro": None, "error_rumbo": None}
            if r["t_centro"] is not None:
                fila["aviso_centro"] = float(r["dur"] - r["t_centro"])
            if r["recibidos"]:
                est = red.rumbo_estimado(r)
                fila["aviso_red"] = float(r["dur"] - r["recibidos"][0][0])
                fila["error_rumbo"] = float(abs((est - rumbo + 180) % 360 - 180))
                fila["estacas"] = sorted({int(j) for _, j, _, _ in r["recibidos"]})
            runs.append(fila)
            print("red", fila, flush=True)
    res["red"] = runs

    with open(os.path.join(AQUI, "resultados.json"), "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1)
    print("Guardado resultados.json")


if __name__ == "__main__":
    main()
