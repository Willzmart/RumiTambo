![RumiTambo](recursos/logo.png)

# RumiTambo v0.4 (prototipo)

Pedidos, inventario y alertas del almacén, rendimiento de equipos en operación y cálculo de flota para mina subterránea y superficial. Módulo de la suite Rumi.

## Abrir en tu PC
```
pip install -r requirements.txt
streamlit run app.py
```
La primera vez elige **Cargar demostración** (seis meses de datos inventados) o **Crear almacén vacío**.
En la demostración, el PIN de todos es `rumi2027`:

| Usuario | Puede |
|---|---|
| `mina` | Pedir materiales y confirmar que llegaron |
| `supervisor` | Pedir, aprobar o rechazar |
| `almacen` | Despachar, recibir compras, registrar devoluciones |
| `operador` | Registrar el estado y los ciclos de su equipo |
| `jefe` | Todo, incluidos compras, conteo físico y configuración |

Para empezar de cero, cierra la app y borra la carpeta `datos/`.

¿Ya registraste datos en una versión anterior? Copia su carpeta `datos/` dentro de esta y seguirán ahí.

## Publicar en Streamlit Cloud
El disco de Streamlit Cloud no es permanente: sin una base externa **perderás los datos** cuando se reinicie.
Crea una base PostgreSQL (por ejemplo, en Supabase) y pega su dirección en *Settings → Secrets*:
```
DATABASE_URL = "postgresql://usuario:clave@servidor:5432/base"
```
Las tablas se crean solas. Haz la configuración inicial enseguida, antes de compartir el enlace: el primero que entra crea al jefe.
No publiques la demostración con datos reales, porque su PIN es conocido.

## Conectar con RumiRurak
Copia `puente_rumirurak.py` en RumiRurak y sigue el ejemplo del inicio del archivo. Genera un JSON que se sube en **Pedidos → Desde RumiRurak**.
La app busca cada material por código o nombre, convierte kg a cartuchos y pide confirmar lo que no reconoce.

## Equipos
- **En vivo:** el operador marca en el celular si su equipo opera, está en demora, stand-by, mantenimiento o falla, y toca «Ciclo terminado» en cada viaje o taladro. El tablero se actualiza cada 15 segundos. Es tan inmediato como el registro del operador: no lee sensores ni GPS, y necesita señal.
- **Registrar guardia:** para labores sin señal, se anota todo al salir.

| Indicador | Cálculo |
|---|---|
| Disponibilidad mecánica | (horas totales − falla − mantenimiento) ÷ horas totales |
| Uso de la disponibilidad | (operando + demora) ÷ horas disponibles |
| Eficiencia operativa | operando ÷ (operando + demora) |
| Rendimiento | producción ÷ horas operando |
| Entre fallas / reparación | horas trabajadas ÷ fallas · horas en falla ÷ fallas |

Cada mina define estos indicadores a su manera: antes de comparar con otra, revisa que usen las mismas fórmulas.

## Flota
Tres casos: avance subterráneo, tajeo y superficie. Con 24 h o más registradas de un tipo de equipo, usa su disponibilidad y uso medidos en los últimos 30 días.
- Perforación y sostenimiento: horas de trabajo ÷ horas efectivas por equipo.
- Cargadores y camiones: simulación de 4,000 viajes con cola. El simulador reproduce el caso de jumbos y taller de Sahba y Hindle (2013) y la tabla 7 de Komljenovic y otros (2004).
- **La cola calculada no cubre todas las esperas.** En Chibuluma South, el modelo da de 1 a 6 min por viaje y se midieron de 7 a 19. La diferencia va en «Otras esperas por viaje»: 5 min al abrir en subterránea. Mide la tuya.
- Rampa de un solo carril: el que baja cede el paso. Fórmula propia, entre 8 % y 20 % por debajo de una simulación independiente en los casos probados.
- Costos: US$/t = (cargadores × costo + camiones × costo) ÷ t por hora. Los valores al abrir son ejemplos.
- Reserva: distribución binomial con la disponibilidad mecánica.
- No considera límites de ventilación, flotas mixtas ni equipos auxiliares. Las velocidades las pones tú: no salen de la pendiente ni de la potencia.
- Los valores iniciales son puntos de partida, no recomendaciones.

## Reglas
- El stock es la suma de los movimientos; no se edita. Un conteo físico genera un ajuste con motivo.
- Sale primero el lote que vence antes. Un lote vencido no se puede despachar.
- Explosivos y accesorios exigen lote, vencimiento, guía de ingreso, vale de salida y un aprobador distinto del solicitante.
- Explosivos, accesorios y materiales generales van en almacenes separados.
- Las salidas se valorizan a costo promedio ponderado.

## Alertas
Punto de pedido = d·L + z·√(L·σd² + d²·σL²), con consumo neto diario de los últimos 90 días, incluidos los días sin consumo.
- Si un material sale pocas veces (en promedio, más de 1.32 días entre consumos), se usa el percentil de 4,000 plazos simulados con el método de Willemain y otros (2004), con dos cambios explicados en `calculo.py`.
- Con 4 o más compras recibidas, el plazo se mide de esas compras; antes, sale del catálogo.
- Con menos de 14 días de historial solo cuenta el stock mínimo fijo.

El nivel de servicio depende de la criticidad: 98 % vital, 95 % esencial y 90 % deseable. Se cambia en Configuración.

| Estado | Significa |
|---|---|
| Sin stock | No queda nada vigente |
| Crítico | Se acaba antes de que pueda llegar la reposición, o está bajo el mínimo fijo |
| Pedir ya | Llegó al punto de pedido y nada en camino lo cubre |
| Compra en camino | Está bajo, pero lo que viene alcanza |

La fórmula supone que el consumo de un día no depende del anterior. Si cambia el plan de minado, el historial no lo sabe: revisa el pedido a mano.

## Qué se tomó de cada paper
| Paper | En la app |
|---|---|
| Willemain y otros (2004) | Punto de pedido de repuestos de consumo esporádico |
| Pinçe y otros (2021) | Concluye que ningún método gana siempre; por eso la app no promete un pronóstico mejor sin datos de tu mina |
| Muniz y otros (2021) | Criticidad con 14 criterios y pesos. Los cortes entre clases son de la app |
| Kök y Shang (2014) | Contar más seguido donde el error o el valor es mayor. Los plazos de 30, 90 y 180 días son de la app |
| Ketterling (2020) | Aviso de capacidad del polvorín y registro de cada conteo |
| Lamarre | Nivel de servicio por clase de repuesto |
| Sahba y Hindle (2013) | Comprobación del simulador de colas |
| González y Seccatore (2020) | Rendimiento de perforación y avance por disparo en mina pequeña |
| Komljenovic y otros (2004) | Comprobación de colas, relación entre camión y cuchara, costo por número de camiones |
| Samatemba y otros (2020) | Disponibilidad y uso iniciales en subterránea; esperas reales por viaje; valores de comparación |
| Basharaf y otros (2026) | Índice ponderado y valores de comparación. No se usa su cuello de botella: señala al equipo que más aporta, no al que peor rinde |
| Dammers y otros (2019) | Contexto: compara trenes, camiones y fajas en minas muy grandes; no trata tráfico en rampas |
| Bakker y otros (2012), Brenda Mines (1982), Mine Stores | Contexto; sin cálculo propio en la app |

## Límites de esta versión
- Necesita conexión; no funciona sin señal en interior mina.
- Las alertas se ven en la app; no envía correos ni mensajes.
- Cada material vive en un solo almacén; no hay transferencias.
- Registrar una compra no envía nada al proveedor.
- El reporte de polvorines **no es el formato oficial de SUCAMEC**. Confirma los campos, la vigencia de la norma y la compatibilidad de cada producto.
- Costos en dólares, sin tipo de cambio ni IGV.

## Pruebas
`python -m pytest` (con `TEST_PG_URL` también corre en PostgreSQL; **borra las tablas** de esa base, usa una vacía).
