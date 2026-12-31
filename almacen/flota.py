"""Dimensionamiento de flota para el ciclo de minado, subterráneo y superficial. Solo cálculo: no toca la base."""
import heapq
import math
import numpy as np

EPS = 1e-9


def techo(x):
    return max(0, math.ceil(x - 1e-6))


def con_reserva(n_op, dm, confianza):
    """Menor flota con la que se tienen n_op equipos disponibles con esa confianza (distribución binomial)."""
    if n_op <= 0:
        return 0
    n = n_op
    while sum(math.comb(n, k) * dm ** k * (1 - dm) ** (n - k) for k in range(n_op, n + 1)) < confianza:
        n += 1
        if n > 20 * n_op + 50:
            break
    return n


def por_horas(trabajo_dia, rend, h_dia, dm, uso, confianza):
    """Equipos para un trabajo diario dado su rendimiento por hora efectiva.
    uso = uso de la disponibilidad × eficiencia operativa."""
    h_nec = trabajo_dia / rend
    h_eq = h_dia * uso
    n_op = techo(h_nec / h_eq)
    n_min = techo(h_nec / (h_eq * dm))
    return dict(horas=h_nec, operando=n_op, minimo=n_min, reserva=max(n_min, con_reserva(n_op, dm, confianza)),
                ocupacion=h_nec / (n_min * h_eq * dm) if n_min else 0.0)


def pases(capacidad_t, t_pase):
    """Pases para llenar un camión y toneladas que lleva. Si faltara más de 10 %, se da un pase parcial."""
    k = max(1, math.floor(capacidad_t * 1.05 / t_pase))
    if k * t_pase < 0.9 * capacidad_t:
        k += 1
    return k, min(k * t_pase, capacidad_t)


def t_cuchara(cuchara_m3, llenado, dens, esponjamiento, tope_t=None):
    t = cuchara_m3 * llenado * dens / (1 + esponjamiento)
    return min(t, tope_t) if tope_t else t


def viaje(tramos):
    """Minutos de ida cargado y de vuelta vacío. tramos: [(metros, km/h cargado, km/h vacío)]"""
    return sum(d / 1000 / a * 60 for d, a, _ in tramos), sum(d / 1000 / b * 60 for d, _, b in tramos)


def factor_acople(n, t_carga, c, t_ciclo):
    """Match factor: 1 = camiones y cargadores equilibrados; menos de 1 = el cargador espera."""
    return n * t_carga / (c * t_ciclo)


def _tiempos(g, media, cv, n, dist):
    if cv <= 0 or media <= 0:
        return np.full(n, media)
    if dist == "exp":
        return g.exponential(media, n)
    s = math.sqrt(math.log(1 + cv * cv))
    return g.lognormal(math.log(media) - s * s / 2, s, n)


def simular(n, c, t_carga, t_resto, cv=0.2, dist="lognormal", viajes=4000, semilla=3):
    """n camiones y c cargadores con una sola cola por orden de llegada. Tiempos en minutos.
    Devuelve viajes por hora, ocupación de los cargadores y espera media por viaje."""
    g = np.random.default_rng(semilla)
    a, b = _tiempos(g, t_carga, cv, viajes, dist).tolist(), _tiempos(g, t_resto, cv, viajes + n, dist).tolist()
    # salida escalonada, para que el arranque no forme una cola que no existiría
    llega = [(i * (t_carga + t_resto) / n, i) for i in range(n)]
    heapq.heapify(llega)
    libre = [0.0] * c
    corte, esp, ocu, fin0, ult = viajes // 5, 0.0, 0.0, None, 0.0
    for k in range(viajes):
        t, i = heapq.heappop(llega)
        ini = max(t, heapq.heappop(libre))
        fin = ini + a[k]
        heapq.heappush(libre, fin)
        heapq.heappush(llega, (fin + b[k], i))
        if k == corte:
            fin0 = ini
        if k >= corte:
            esp += ini - t
            ocu += a[k]
            ult = ini
    v = viajes - corte
    h = (ult - fin0) / 60
    return dict(viajes_h=(v - 1) / h, ocupacion=min(1.0, ocu * (v - 1) / v / (h * 60 * c)), espera=esp / v)


def cruces(n, c, t_carga, t_resto, t_sube, t_baja, t_refugio):
    """Minutos que pierde un camión por viaje al ceder el paso en una rampa de un solo carril.
    En cada bajada cruza a los que ya subían y a los que entran mientras baja; por cada cruce espera, en promedio,
    medio tramo entre refugios (ida del otro más vuelta suya). Se itera porque la espera reduce el tráfico."""
    if n < 2 or t_refugio <= 0:
        return 0.0
    w = 0.0
    for _ in range(60):
        q = min((n - 1) / (t_carga + t_resto + w), c / t_carga)  # los demás camiones, por minuto
        w = (w + q * (t_sube + t_baja) * t_refugio / 2) / 2
    return w


def pases_optimos(t_pase, t_acomodo, t_viaje):
    """Pases por camión que equilibran la productividad del cargador y la del camión.
    Fórmula 17 de Komljenovic, Paraszczak y Fytas (2004), según Popovic."""
    return (1 + math.sqrt(1 + 4 * t_acomodo * (t_pase + t_acomodo + t_viaje) / t_pase ** 2)) / 2


def acarreo(req_tph, carga_t, t_carga, t_resto, cv=0.2, tope=80, rampa=None, costos=None):
    """Menor combinación de cargadores y camiones que alcanza las t por hora efectiva, contando la cola.
    rampa: (min subiendo, min bajando, min por tramo entre refugios). costos: (US$/h cargador, US$/h camión)."""
    def punto(n, c):
        cr = cruces(n, c, t_carga, t_resto, *rampa) if rampa else 0.0
        s = simular(n, c, t_carga, t_resto + cr, cv)
        p = s["viajes_h"] * carga_t
        return dict(camiones=n, tph=p, ocupacion=s["ocupacion"], espera=s["espera"], cruce=cr,
                    acople=factor_acople(n, t_carga, c, t_carga + t_resto + cr),
                    costo=(c * costos[0] + n * costos[1]) / p if costos else None)
    c0 = max(1, techo(req_tph * t_carga / 60 / carga_t))
    for c in range(c0, c0 + 6):
        curva, previo = [], 0.0
        for n in range(1, tope + 1):
            curva.append(punto(n, c))
            p = curva[-1]["tph"]
            if p >= req_tph:
                for k in range(n + 1, n + 7):  # unos puntos más, para ver qué se gana y a qué costo
                    curva.append(punto(k, c))
                r = dict(curva[n - 1], cargadores=c, curva=curva)
                if costos:
                    r["barato"] = min(curva[n - 1:], key=lambda x: x["costo"])
                return r
            if curva[-1]["acople"] > 1.6 and p < previo * 1.003:
                break  # más camiones ya no suman: hace falta otro cargador
            previo = max(previo, p)
    return None


def disparo(ancho, alto, forma, largo, eficiencia, sobre, dens):
    """Avance, volumen in situ y toneladas de un disparo en una labor."""
    av = largo * eficiencia
    v = ancho * alto * forma * av * (1 + sobre)
    return dict(avance=av, volumen=v, t=v * dens)


def frentes(disparos_dia, ciclo_h, h_dia, ventanas):
    """Frentes para cumplir los disparos diarios. ventanas: voladuras permitidas por día."""
    por_frente = min(h_dia / ciclo_h, ventanas)
    return dict(por_frente=por_frente, frentes=techo(disparos_dia / por_frente))


def banco(t_dia, burden, espac, altura, sobreperf, dens):
    """Metros y taladros por día en un banco con taladros verticales."""
    t_tal = burden * espac * altura * dens
    n = t_dia / t_tal
    return dict(t_taladro=t_tal, taladros=n, metros=n * (altura + sobreperf), t_m=t_tal / (altura + sobreperf))
