# TODO

## Doing
- **Backtester EMA200-PBR v2** — spec cerrado y validado (15 meses, 68 trades):
  - Contexto H1: E50 vs E200 bias + pendiente 1 vela (vela H1 cerrada).
  - M5: E50/E200 alineadas + pendiente 3 velas; >=2 toques a E200 en ultimas 20 velas.
  - Entrada reject2: vela A (i-1 o i-2) cierra contra la tendencia cruzando E200, y la vela actual cierra a favor con cuerpo limpio -> entrada al cierre.
  - Jornada completa L-V (0000-2400 servidor). SL = extremo 2 velas + 20 pts, TP 2R, 1% riesgo, 1 operacion a la vez.
  - Costos: spread real del CSV + comision 5 pts ($0.50 en 0.10 lote, son los numeros reales).
  - Salidas: report.html (grafico de velas SVG por trade), report.txt, trades.csv (con slopes para calibrar), equity.csv/svg.
  - Resultado actual: 68 trades, WR 50% vs BE 33.3%, E +0.40R, PF 1.75, net +$3024, DD 8.3% desde peak.
  - Pendiente: exportar mas historia (2024+) para blindar significancia; calibrar threshold de pendientes con trades.csv; confirmar costos si el broker cambia.

## Next (ideas)
- **Indicador MQL5 en vivo (fase B)**: VIEWER que marca E200/E50 M5, los toques, flecha en el reject2 y Alert/Push cuando se completa el patron. Se corre junto a RiskTarget.
- **Boton "Orden real"**: enviar mercado Buy/Sell con SL/TP pendientes exactos del panel. Validar stop-level/spread antes de mandar; reusar lote calculado.
- **Boton "Trailing" (toggle)** — detalle fino:
  - Apunta a la posicion real abierta del simbolo (con magic propio o manual).
  - Inputs nuevos: `TrailAfterPips` (pips de ganancia sobre Entry para activar), `TrailFirstPips` (mover SL a Entry + N pips al activar = breakeven enganchado), `TrailStepPips` (distancia que conserva el trailing).
  - Live: recomputar cada tick con Ask/Bid segun lado — Buy: SL = max(high)-step; Sell: SL = min(low)+step. Nunca dejar el SL del lado equivocado del precio.
  - Respectar stop-level del broker: clamp + warning si queda dentro del floor.
  - Persistir el toggle en settings; color ON/OFF; ubicarlo en la fila de bloques sin romper el layout compacto.

## Hecho
- **v0.6** Backtest v2: entrada reject2 (A en i-1/i-2 + cierre a favor), jornada completa, comision real 5 pts, loader tolera M1 (resample a M5) y CSV MT5 nativo, report.html con velas SVG por trade.
- **v0.5/v0.5.1** Backtest cc (bias H1 + pullback M5 + validacion matematica); loader tolera CSV nativo MT5 y deriva H1 del M5.
- **v0.4** ExportHistory.mq5: script MQL5 que exporta M5/H1 a CSV (no opera).
- **v0.3.x** RiskTarget.mq5 completo (labels right-align, HIDDEN, overrides SL/TP, persistencia); eliminado RSK.mq5.