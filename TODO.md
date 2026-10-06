# TODO

## Doing
- Sin tarea en curso (v0.3 cerrado)

## Next (ideas)
- **Botón "Orden real"**: enviar mercado Buy/Sell con SL/TP pendientes exactos del panel. Validar stop-level/spread antes de mandar; reusar lote calculado.
- **Botón "Trailing" (toggle)** — detalle fino:
  - Apunta a la posición real abierta del símbolo (con magic propio o manual).
  - Inputs nuevos: `TrailAfterPips` (pips de ganancia sobre Entry para activar), `TrailFirstPips` (mover SL a Entry + N pips al activar = breakeven enganchado), `TrailStepPips` (distancia que conserva el trailing).
  - Live: recomputar cada tick con Ask/Bid segun lado — Buy: SL = max(high)-step; Sell: SL = min(low)+step. Nunca dejar el SL del lado equivocado del precio.
  - Fix: aplicar solo ante eventos (no hay tick), no mover por precio.
  - Respetar stop-level del broker: clamp + warning si queda dentro del floor.
  - Persistir el toggle en settings; color ON/OFF; ubicarlo en la fila de bloques sin romper el layout compacto.
- **Backtester / validador de estrategia**: medir si la estrategia es viable con datos historicos (winrate, RR, expectancy, drawdown, serie de resultados). Requiere definir primero la regla de entrada.

## Hecho (v0.3)
- Right-align de labels EN/SL/TP debajo de cada linea, legibles y ocultos fuera de rango
- Recalcular labels al redimensionar/scroll (CHART_CHANGE fuerza Draw)
- Truncar avisos al ancho del panel
- Resetear overrides SL/TP al editar campos o cambiar de bloque
- Convertir los $ a la moneda de la cuenta (con aviso si no hay par)
- Persistir overrides de SL/TP entre sesiones
- Vista previa de arrastre de Entry en Live
- Eliminado RSK.mq5 (obsoleto, superado por RiskTarget.mq5)