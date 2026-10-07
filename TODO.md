# TODO

## Doing
- **Backtester EMA200-PBR (Path A)** — spec cerrado:
  - Datos: script `ExportHistory.mq5` (NO es EA, no opera) exporta M5+H1 EURUSD a CSV (F5).
  - Ventana: 11:00-16:30 hora servidor (= 06:00-11:30 Arg con broker UTC+2). Inputs.
  - A/H1: E50 vs E200 bias, pendiente signo sobre 1 vela (umbral 0; calibrar con distribución real en signals.csv).
  - B/M5: E50/E200 alineadas a la tendencia, pendiente sobre 3 velas, y >=2 toques a E200 en ultimas 20 velas M5 (toque = extremo atraviesa + cierra del lado de la tendencia).
  - C/M5: vela que intenta romper contra la tendencia (cuerpo cruza E200) + vela SIGUIENTE cierra con >=90% retrazado del cuerpo -> entrada al cierre.
  - SL: extremo de las 2 velas del pullback [i-2,i-1] + buffer 20 pts (2 pips). TP 2R neto (sin parciales ni BE). Riesgo 1% equity.
  - Costos: spread real del CSV + slippage 0 (ajustable); comision por declarar. 1 operacion a la vez; la gestion sigue tras cerrar la ventana.
  - Salidas: n trades, winrate vs breakeven 33.3% (RR 2), expectancy R y $, profit factor, drawdown max, racha max perdidas, mensualidad, equity (SVG/CSV), slopes por señal.
  - Pendiente: calibrar pendientes con signals.csv real; confirmar costos de la propfirm.

## Next (ideas)
- **Boton "Orden real"**: enviar mercado Buy/Sell con SL/TP pendientes exactos del panel. Validar stop-level/spread antes de mandar; reusar lote calculado.
- **Boton "Trailing" (toggle)** — detalle fino:
  - Apunta a la posicion real abierta del simbolo (con magic propio o manual).
  - Inputs nuevos: `TrailAfterPips` (pips de ganancia sobre Entry para activar), `TrailFirstPips` (mover SL a Entry + N pips al activar = breakeven enganchado), `TrailStepPips` (distancia que conserva el trailing).
  - Live: recomputar cada tick con Ask/Bid segun lado — Buy: SL = max(high)-step; Sell: SL = min(low)+step. Nunca dejar el SL del lado equivocado del precio.
  - Fix: aplicar solo ante eventos (no hay tick), no mover por precio.
  - Respetar stop-level del broker: clamp + warning si queda dentro del floor.
  - Persistir el toggle en settings; color ON/OFF; ubicarlo en la fila de bloques sin romper el layout compacto.

## Hecho (v0.3)
- Right-align de labels EN/SL/TP debajo de cada linea, legibles y ocultos fuera de rango
- Recalcular labels al redimensionar/scroll (CHART_CHANGE fuerza Draw)
- Truncar avisos al ancho del panel
- Resetear overrides SL/TP al editar campos o cambiar de bloque
- Convertir los $ a la moneda de la cuenta (con aviso si no hay par)
- Persistir overrides de SL/TP entre sesiones
- Vista previa de arrastre de Entry en Live
- Eliminado RSK.mq5 (obsoleto, superado por RiskTarget.mq5)
- Spec cerrado EMA200-PBR (A: bias H1, B: >=2 toques E200 M5 en 20 velas, C: vela rompe + siguiente cierra >=90%; SL 2 velas pullback + 20pts; TP 2R; 1% riesgo; ventana servidor 11:00-16:30)