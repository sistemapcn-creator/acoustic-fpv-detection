"""Detector acustico de drones FPV (prototipo heuristico, sin modelo entrenado).

Busca en el sonido un "peine" de armonicos sostenido, que es la firma de las
helices, y avisa cuando se mantiene durante cerca de un segundo.

Uso:
    python detector.py demo              prueba con audio sintetico
    python detector.py wav archivo.wav   analiza una grabacion (PCM 16 bits)
    python detector.py mic               escucha el microfono en directo
    python detector.py mic --canales 4   con 4 microfonos en cruz (E, O, N, S)
    python detector.py sistema           escucha lo que suena en el PC (sin microfono)
    python detector.py dispositivos      lista las entradas de audio
Opciones de mic y sistema: --grabar guarda cada evento en capturas/ ; mic --mudo quita el pitido.
"""
import argparse
import queue
import sys
import wave
from collections import deque

import numpy as np

SR = 16000            # frecuencia de muestreo, Hz
FRAME = SR // 2       # ventana de analisis: 0,5 s
HOP = SR // 4         # una decision cada 0,25 s
NFFT = 2048
F0_BUSCA = (70.0, 1600.0)   # rango en el que se busca la fundamental
F0_DRON = 300.0       # por debajo de esto se asume voz o motor de combustion
ARMONICOS = 5
PUNTOS_MIN = 7.0      # dB medios de los armonicos sobre los valles (solo ruido: unos 4)
FUERTE_DB = 6.0
FUERTES_MIN = 3       # armonicos que deben destacar con claridad
VOTOS = (3, 4)        # alarma si 3 de las ultimas 4 ventanas dan positivo
PUNTOS_LARGO = 6.0    # umbral sobre el espectro promediado de las 3 ultimas ventanas
PUNTOS_SEGUIR = 5.5   # umbral para no soltar un dron que ya se venia siguiendo
SALTO_F0 = 0.12       # cambio relativo de frecuencia admitido entre ventanas seguidas
TENDENCIA_DB = 1.5    # dB/s a partir de los cuales se dice que se acerca o se aleja
C_SONIDO = 343.0
NIVEL_MUDO = -60.0    # dBFS; por debajo, la entrada se considera sin senal
RADIO_MIC = 0.10      # distancia de cada microfono al centro de la cruz, m

_F0S = np.geomspace(*F0_BUSCA, 260)
_VENTANA = np.hanning(NFFT)


def espectro(x):
    """Espectro de potencia medio de la ventana, en dB."""
    segs = np.lib.stride_tricks.sliding_window_view(x, NFFT)[:: NFFT // 2]
    p = (np.abs(np.fft.rfft(segs * _VENTANA, axis=1)) ** 2).mean(axis=0)
    return 10 * np.log10(p + 1e-12)


def contraste(db, f0):
    """Cuanto sobresalen los armonicos de f0 respecto a los valles que hay entre ellos.

    Devuelve (media en dB, numero de armonicos claros). Al comparar cada pico con
    sus valles vecinos no importa la inclinacion del espectro ni el nivel de ruido,
    y la fundamental real gana a sus multiplos y submultiplos.
    """
    df = SR / NFFT
    difs = []
    for k in range(1, ARMONICOS + 1):
        f = k * f0
        if f * 1.03 + f0 / 2 >= SR / 2:
            break
        pico = db[int(f * 0.97 / df) : int(np.ceil(f * 1.03 / df)) + 1].max()
        valles = []
        for g in (f - f0 / 2, f + f0 / 2):
            lo = int((g - 0.1 * f0) / df)
            hi = max(lo + 1, int(np.ceil((g + 0.1 * f0) / df)) + 1)
            valles.append(db[lo:hi].mean())
        difs.append(pico - np.mean(valles))
    if len(difs) < FUERTES_MIN:
        return -99.0, 0
    difs = np.array(difs)
    return float(difs.mean()), int((difs > FUERTE_DB).sum())


def mejor(db):
    """Mejor candidato del espectro: (puntos, armonicos claros, f0)."""
    return max(contraste(db, f) + (f,) for f in _F0S)


def es_dron(puntos, fuertes, f0, minimo=PUNTOS_MIN, claros=FUERTES_MIN):
    return puntos >= minimo and fuertes >= claros and f0 >= F0_DRON


def analizar(frame):
    """Devuelve (puntos, f0, es_dron) para una ventana mono aislada."""
    if np.sqrt(np.mean(frame ** 2)) < 1e-5:
        return 0.0, 0.0, False
    puntos, fuertes, f0 = mejor(espectro(frame))
    return puntos, f0, es_dron(puntos, fuertes, f0)


def nivel_armonicos(db, f0):
    """Nivel medio (dB) de los armonicos de f0: sube cuando el dron se acerca."""
    df = SR / NFFT
    picos = [db[int(k * f0 * 0.97 / df) : int(np.ceil(k * f0 * 1.03 / df)) + 1].max()
             for k in range(1, ARMONICOS + 1) if k * f0 * 1.03 < SR / 2]
    return float(np.mean(picos))


def retardo_gcc(a, b, tau_max, interp=16):
    """Segundos que la senal a llega despues que b (GCC-PHAT, banda 300-6000 Hz)."""
    n = len(a) + len(b)
    r = np.fft.rfft(a, n) * np.conj(np.fft.rfft(b, n))
    r /= np.abs(r) + 1e-12
    f = np.fft.rfftfreq(n, 1 / SR)
    r[(f < 300) | (f > 6000)] = 0
    cc = np.fft.irfft(r, n * interp)
    m = int(interp * SR * tau_max) + 1
    cc = np.concatenate((cc[-m:], cc[: m + 1]))
    return (np.argmax(cc) - m) / (interp * SR)


def rumbo(frame4):
    """Direccion del sonido en grados (0 = Este, 90 = Norte). Canales: E, O, N, S."""
    tmax = 2 * RADIO_MIC / C_SONIDO * 1.2
    t_eo = retardo_gcc(frame4[:, 0], frame4[:, 1], tmax)
    t_ns = retardo_gcc(frame4[:, 2], frame4[:, 3], tmax)
    return float(np.degrees(np.arctan2(-t_ns, -t_eo)) % 360)


class Detector:
    """Sigue al dron de una ventana a la siguiente.

    Ademas de la ventana actual usa dos apoyos: el espectro promediado de las
    ultimas ventanas (detecta drones mas debiles) y la frecuencia que venia
    siguiendo (no suelta al dron por una ventana floja). Con el nivel de los
    armonicos estima si se acerca o se aleja.
    """

    def __init__(self):
        self.votos = deque(maxlen=VOTOS[1])
        self.espectros = deque(maxlen=3)
        self.niveles = deque(maxlen=10)   # (tiempo, nivel de armonicos) de las ventanas positivas
        self.pista = None                 # frecuencia base que se viene siguiendo
        self.sin_pista = 0
        self.t = 0.0

    def paso(self, frame):
        """frame: (FRAME,) o (FRAME, canales). Devuelve dict con el resultado."""
        frame = np.atleast_2d(frame.T).T
        mono = frame.mean(axis=1)
        self.t += HOP / SR
        nivel = 20 * np.log10(np.sqrt(np.mean(frame ** 2)) + 1e-12)
        puntos, f0, positivo, db = 0.0, 0.0, False, None
        if nivel > -100:
            db = espectro(mono)
            self.espectros.append(db)
            puntos, fuertes, f0 = mejor(db)
            positivo = es_dron(puntos, fuertes, f0)
            if not positivo and self.pista and es_dron(puntos, fuertes, f0, PUNTOS_SEGUIR, 2) \
                    and abs(np.log(f0 / self.pista)) < SALTO_F0:
                positivo = True
            if not positivo and len(self.espectros) == 3:
                p3, fu3, f3 = mejor(np.mean(self.espectros, axis=0))
                if es_dron(p3, fu3, f3, PUNTOS_LARGO):
                    puntos, f0, positivo = p3, f3, True
        else:
            self.espectros.clear()
        if positivo:
            self.pista, self.sin_pista = f0, 0
            self.niveles.append((self.t, nivel_armonicos(db, f0)))
        else:
            self.sin_pista += 1
            if self.sin_pista > 4:
                self.pista = None
                self.niveles.clear()
        self.votos.append(positivo)
        alarma = sum(self.votos) >= VOTOS[0]
        tendencia = None
        if alarma and len(self.niveles) >= 5:
            ts, ns = zip(*self.niveles)
            tendencia = float(np.polyfit(ts, ns, 1)[0])
        r = rumbo(frame) if alarma and frame.shape[1] >= 4 else None
        return {"puntos": puntos, "f0": f0, "alarma": alarma, "rumbo": r, "nivel": nivel,
                "tendencia": tendencia}


def recorrer(x):
    det = Detector()
    for i in range(0, len(x) - FRAME + 1, HOP):
        yield (i + FRAME) / SR, det.paso(x[i : i + FRAME])


# ---------- audio sintetico para la demo ----------

def _ruido(n, rng):
    blanco = rng.standard_normal(n)
    grave = np.cumsum(rng.standard_normal(n))
    grave -= np.convolve(grave, np.ones(800) / 800, mode="same")
    x = blanco + 0.5 * grave / grave.std()
    return x / x.std()


def _armonico(f, rng, n_arm, caida=1.0):
    fase = 2 * np.pi * np.cumsum(f) / SR
    x = np.zeros(len(f))
    for k in range(1, n_arm + 1):
        if k * f.max() < SR / 2:
            x += np.sin(k * fase + rng.uniform(0, 6.28)) / k ** caida
    return x


def sint_dron(seg, rng, base=600.0):
    t = np.arange(int(seg * SR)) / SR
    gas = base + 60 * np.sin(2 * np.pi * 0.2 * t + rng.uniform(0, 6.28))
    x = sum(_armonico(gas * (1 + 0.04 * (m - 1.5)), rng, 8) for m in range(4))
    return x / x.std()


def sint_voz(seg, rng):
    t = np.arange(int(seg * SR)) / SR
    f0 = 170 + 50 * np.sin(2 * np.pi * 0.7 * t) + 20 * np.sin(2 * np.pi * 2.3 * t)
    silabas = (np.sin(2 * np.pi * 3.5 * t) > -0.2).astype(float)
    x = _armonico(f0, rng, 20, caida=1.2) * silabas
    return x / x.std()


def sint_moto(seg, rng):
    t = np.arange(int(seg * SR)) / SR
    x = _armonico(95 + 10 * np.sin(2 * np.pi * 0.3 * t), rng, 30, caida=0.7)
    return x / x.std()


def sint_tono(seg, rng):
    t = np.arange(int(seg * SR)) / SR
    x = np.sin(2 * np.pi * 1000 * t)
    return x / x.std()


def mezclar(senal, rng, snr_db):
    return senal * 10 ** (snr_db / 20) + _ruido(len(senal), rng)


def _resumen(x):
    res = list(recorrer(x))
    frac = np.mean([r["alarma"] for _, r in res])
    primera = next((t for t, r in res if r["alarma"]), None)
    return frac, primera


def demo():
    rng = np.random.default_rng(7)
    seg = 10
    print("Caso                          % en alarma   primer aviso")
    casos = [("solo ruido", _ruido(seg * SR, rng))]
    for snr in (10, 0, -5, -10, -15):
        casos.append((f"dron, SNR {snr:+d} dB", mezclar(sint_dron(seg, rng), rng, snr)))
    casos.append(("dron acelerando (900 Hz)", mezclar(sint_dron(seg, rng, 900), rng, 0)))
    for nombre, f in (("voz", sint_voz), ("moto", sint_moto), ("tono de 1 kHz", sint_tono)):
        casos.append((f"{nombre}, SNR +10 dB", mezclar(f(seg, rng), rng, 10)))
    for nombre, x in casos:
        frac, primera = _resumen(x)
        aviso = f"{primera:.2f} s" if primera else "-"
        print(f"{nombre:<30}{100 * frac:>8.0f} %   {aviso:>10}")

    print("\nRumbo con 4 microfonos simulados (dron, SNR +5 dB)")
    s = sint_dron(2, rng)
    esp = np.fft.rfft(s)
    f = np.fft.rfftfreq(len(s), 1 / SR)
    pos = RADIO_MIC * np.array([[1, 0], [-1, 0], [0, 1], [0, -1]])
    for real in (20, 135, 250, 330):
        u = np.array([np.cos(np.radians(real)), np.sin(np.radians(real))])
        canales = []
        for p in pos:
            tau = -(p @ u) / C_SONIDO
            canales.append(mezclar(np.fft.irfft(esp * np.exp(-2j * np.pi * f * tau), len(s)), rng, 5))
        est = rumbo(np.stack(canales, axis=1)[:FRAME])
        print(f"  real {real:>3} grados -> estimado {est:5.1f} grados")


# ---------- entradas reales ----------

def leer_wav(ruta):
    with wave.open(ruta, "rb") as w:
        if w.getsampwidth() != 2:
            sys.exit("El WAV debe ser PCM de 16 bits.")
        sr, ch = w.getframerate(), w.getnchannels()
        x = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(float) / 32768
    x = x.reshape(-1, ch)
    if sr != SR:
        from math import gcd
        from scipy.signal import resample_poly
        g = gcd(SR, sr)
        x = resample_poly(x, SR // g, sr // g, axis=0)
    return x


def linea(t, r):
    barra = "#" * int(min(r["puntos"], 20))
    txt = f"{t:7.2f} s  nivel {r['nivel']:4.0f} dBFS  {r['puntos']:5.1f} dB  {r['f0']:6.0f} Hz  {barra:<20}"
    if r["alarma"]:
        txt += "  *** ALERTA DRON ***"
        td = r["tendencia"]
        if td is not None and abs(td) >= TENDENCIA_DB:
            txt += f"  {'SE ACERCA' if td > 0 else 'se aleja'} ({td:+.0f} dB/s)"
        if r["rumbo"] is not None:
            txt += f"  rumbo {r['rumbo']:.0f} grados"
    return txt


def modo_wav(ruta):
    x = leer_wav(ruta)
    alarmas = 0
    for t, r in recorrer(x):
        alarmas += r["alarma"]
        print(linea(t, r))
    print(f"\nVentanas en alarma: {alarmas}")


def guardar_wav(trozos, carpeta="capturas"):
    """Guarda el audio de un evento para poder entrenar o revisar despues."""
    import os
    import time
    ruta_carpeta = os.path.join(os.path.dirname(os.path.abspath(__file__)), carpeta)
    os.makedirs(ruta_carpeta, exist_ok=True)
    ruta = os.path.join(ruta_carpeta, time.strftime("dron_%Y%m%d_%H%M%S.wav"))
    x = np.concatenate(trozos)
    x = x / max(1e-9, np.abs(x).max()) * 0.9
    with wave.open(ruta, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((x * 32767).astype("<i2").tobytes())
    return ruta


def pitido(urgente):
    """Aviso sonoro sin detener el analisis (solo Windows)."""
    try:
        import threading
        import winsound
        threading.Thread(target=winsound.Beep, args=(2400 if urgente else 1700, 180), daemon=True).start()
    except ImportError:
        pass


def escuchar(bloques, canales, pista, grabar=False, sonar=False):
    """Analiza en directo los bloques de audio (muestras, canales) que va recibiendo."""
    det = Detector()
    buf = np.zeros((0, canales))
    t, maximo, avisado = 0.0, -200.0, False
    previo = deque(maxlen=8)      # los 2 s anteriores a la alarma
    evento, cola_fin, pasos = None, 0, 0
    try:
        for bloque in bloques:
            buf = np.concatenate((buf, bloque))
            while len(buf) >= FRAME:
                t += HOP / SR
                r = det.paso(buf[:FRAME])
                print(linea(t, r))
                trozo = buf[:HOP].mean(axis=1)
                if r["alarma"]:
                    if evento is None:
                        evento, pasos = list(previo), 0
                    cola_fin = 4
                    urgente = (r["tendencia"] or 0) >= TENDENCIA_DB
                    if sonar and pasos % (2 if urgente else 4) == 0:
                        pitido(urgente)
                    pasos += 1
                if evento is not None:
                    evento.append(trozo)
                    cola_fin -= not r["alarma"]
                    if cola_fin <= 0 or len(evento) > 240:
                        if grabar:
                            print("Evento guardado:", guardar_wav(evento))
                        evento = None
                previo.append(trozo)
                maximo = max(maximo, r["nivel"])
                if t >= 5 and not avisado and maximo < NIVEL_MUDO:
                    avisado = True
                    print("AVISO: casi no llega sonido. " + pista)
                buf = buf[HOP:]
    except KeyboardInterrupt:
        if grabar and evento:
            print("Evento guardado:", guardar_wav(evento))
        print("Fin.")


def modo_mic(canales, dispositivo, grabar=False, sonar=True):
    try:
        import sounddevice as sd
    except ImportError:
        sys.exit("Falta la libreria de microfono. Instalala con: pip install sounddevice")
    cola = queue.Queue()
    print("Escuchando:", sd.query_devices(dispositivo, "input")["name"], "- Ctrl+C para salir.")
    with sd.InputStream(samplerate=SR, channels=canales, blocksize=HOP, device=dispositivo,
                        callback=lambda d, *_: cola.put(d.copy())):
        escuchar(iter(cola.get, None), canales,
                 "Prueba otra entrada con --dispositivo N (lista: python detector.py dispositivos).",
                 grabar, sonar)


def modo_sistema(grabar=False):
    """Analiza lo que suena por la salida de audio del PC, sin microfono."""
    try:
        import soundcard as sc
    except ImportError:
        sys.exit("Falta la libreria de captura. Instalala con: pip install soundcard")
    import time

    def bloques():
        # Si la salida de audio cambia o se desconecta, se vuelve a enganchar a la nueva.
        while True:
            try:
                salida = sc.default_speaker()
                fuente = sc.get_microphone(id=str(salida.name), include_loopback=True)
                print("Escuchando el audio del PC:", salida.name, "- Ctrl+C para salir.")
                with fuente.recorder(samplerate=SR, channels=1) as rec:
                    while True:
                        yield rec.record(numframes=HOP)
            except RuntimeError:
                print("La salida de audio ha cambiado; reconectando...")
                time.sleep(1)

    escuchar(bloques(), 1, "Reproduce algo en el PC y sube el volumen de la aplicacion.", grabar)


def modo_dispositivos():
    import sounddevice as sd
    for i, d in enumerate(sd.query_devices()):
        if d["max_input_channels"] > 0 and sd.query_hostapis(d["hostapi"])["name"] == "MME":
            marca = "  <- por defecto" if i == sd.default.device[0] else ""
            print(f"{i:>3}  {d['name']}  ({d['max_input_channels']} canales){marca}")


def main():
    ap = argparse.ArgumentParser(description="Detector acustico de drones FPV (prototipo)")
    sub = ap.add_subparsers(dest="modo", required=True)
    sub.add_parser("demo")
    sub.add_parser("dispositivos")
    sub.add_parser("sistema").add_argument("--grabar", action="store_true", help="guarda cada evento en capturas/")
    sub.add_parser("wav").add_argument("ruta")
    m = sub.add_parser("mic")
    m.add_argument("--canales", type=int, default=1)
    m.add_argument("--dispositivo", type=int, default=None)
    m.add_argument("--grabar", action="store_true", help="guarda cada evento en capturas/")
    m.add_argument("--mudo", action="store_true", help="sin pitido de aviso")
    a = ap.parse_args()
    if a.modo == "demo":
        demo()
    elif a.modo == "sistema":
        modo_sistema(a.grabar)
    elif a.modo == "dispositivos":
        modo_dispositivos()
    elif a.modo == "wav":
        modo_wav(a.ruta)
    else:
        modo_mic(a.canales, a.dispositivo, a.grabar, not a.mudo)


if __name__ == "__main__":
    main()
