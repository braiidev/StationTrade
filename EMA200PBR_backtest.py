#!/usr/bin/env python3
"""Backtester de la estrategia EMA200-PBR (bias H1 -> pullback/rechazo M5).

Uso:
  python3 EMA200PBR_backtest.py EURUSD_H1.csv EURUSD_M5.csv [--opciones]

Los CSV los genera ExportHistory.mq5 (columnas separadas por ';':
time;open;high;low;close;tick_volume;spread ; time en epoch hora-servidor).

Salidas en el directorio actual:
  report.txt    -> metricas de viabilidad
  trades.csv    -> detalle de cada operacion (con pendientes para calibrar)
  signals.csv   -> alias de trades.csv
  equity.csv    -> curva de equity por trade
  equity.svg    -> grafico de la curva

Reglas (spec cerrado):
  A: bias H1 = E50 vs E200 con pendiente de 1 vela a favor.
  B: en M5, E50/E200 alineadas a la tendencia, pendiente de N velas (3),
     y >=2 toques a la E200 (extremo atraviesa + cierra del lado de la
     tendencia) en las ultimas M velas.
  C: la vela previa intenta romper contra la tendencia (cuerpo cruza la
     E200) y la vela actual cierra retrazando >= R% de ese cuerpo, del
     lado de la tendencia -> entrada al cierre.
  Gestion: SL = extremo de las 2 velas del pullback + buffer, TP = tp_r x R,
  riesgo fijo de fraccion de equity, 1 operacion a la vez, gestion continua
  fuera de la ventana (solo la entrada esta restringida).
"""

import argparse
import bisect
import calendar
import csv
import math
import sys
from datetime import datetime, timezone


def to_epoch(datestr, timestr):
    y, mo, d = map(int, datestr.split('.'))
    hh, mi, ss = map(int, timestr.split(':'))
    return calendar.timegm((y, mo, d, hh, mi, ss))


def load(path):
    with open(path) as f:
        first = f.readline()
    delim = ';' if ';' in first else '\t'
    rows = []
    with open(path) as f:
        for row in csv.DictReader(f, delimiter=delim):
            try:
                if 'time' in row:
                    t = int(row['time'])
                    o = float(row['open'])
                    h = float(row['high'])
                    l = float(row['low'])
                    c = float(row['close'])
                    spread = int(row['spread'])
                else:
                    t = to_epoch(row['<DATE>'], row['<TIME>'])
                    o = float(row['<OPEN>'])
                    h = float(row['<HIGH>'])
                    l = float(row['<LOW>'])
                    c = float(row['<CLOSE>'])
                    spread = int(row['<SPREAD>'])
            except (KeyError, ValueError):
                continue
            rows.append((t, o, h, l, c, spread))
    if not rows:
        sys.exit('Error: CSV vacio o formato invalido: ' + path)
    return rows


def load_many(paths):
    merged = []
    for p in paths:
        merged += load(p)
    merged.sort(key=lambda r: r[0])
    out = []
    prev = None
    for r in merged:
        if r[0] == prev:
            continue
        out.append(r)
        prev = r[0]
    return out


def derive_h1(m5):
    h1 = []
    cur = None
    for t, o, h, l, c, sp in m5:
        key = t - (t % 3600)
        if cur is None or cur[0] != key:
            if cur:
                h1.append(cur)
            cur = [key, o, h, l, c, sp]
        else:
            cur[2] = max(cur[2], h)
            cur[3] = min(cur[3], l)
            cur[4] = c
            cur[5] = max(cur[5], sp)
    if cur:
        h1.append(cur)
    return h1


def ema_series(vals, period):
    k = 2.0 / (period + 1.0)
    out = [None] * len(vals)
    if len(vals) < period:
        return out
    e = sum(vals[:period]) / period
    out[period - 1] = e
    for i in range(period, len(vals)):
        e = vals[i] * k + e * (1.0 - k)
        out[i] = e
    return out


def hhmm(t):
    return datetime.fromtimestamp(t, timezone.utc).hour * 100 + \
           datetime.fromtimestamp(t, timezone.utc).minute


def in_window(t, ws, we):
    h = hhmm(t)
    return ws <= h < we


def write_csv(path, header, rows):
    with open(path, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def write_svg(path, xs, ys, title):
    if not xs:
        return
    w, h, pad = 1000, 420, 60
    xmin, xmax = min(xs), max(xs)
    ymin, ymax = min(ys), max(ys)
    if xmax == xmin:
        xmax += 1
    rng = (ymax - ymin) or 1.0
    def X(x): return pad + (x - xmin) / (xmax - xmin) * (w - 2 * pad)
    def Y(y): return h - pad - (y - ymin) / rng * (h - 2 * pad)
    pts = ' '.join('%.1f,%.1f' % (X(x), Y(y)) for x, y in zip(xs, ys))
    html = []
    html.append('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d">' % (w, h))
    html.append('<rect width="%d" height="%d" fill="#141414"/>' % (w, h))
    html.append('<text x="%d" y="32" fill="#eee" font-family="Consolas" font-size="14">%s</text>' % (pad, title))
    html.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#666" stroke-width="1"/>' %
                (pad, Y(ymin), w - pad, Y(ymin)))
    html.append('<polyline points="%s" fill="none" stroke="#ffa500" stroke-width="2"/>' % pts)
    html.append('<text x="%d" y="%.1f" fill="#aaa" font-family="Consolas" font-size="11">$%.0f</text>' % (pad, Y(ymax) - 6, ymax))
    html.append('<text x="%d" y="%.1f" fill="#aaa" font-family="Consolas" font-size="11">$%.0f</text>' % (pad, Y(ymin) + 12, ymin))
    html.append('</svg>')
    with open(path, 'w') as f:
        f.write('\n'.join(html))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('m5_csv', nargs='+',
                    help='CSV(s) M5 (MT5 nativo o ExportHistory). Si son varios, se fusionan.')
    ap.add_argument('--h1-csv', default=None,
                    help='Opcional: CSV H1. Si no se pasa, H1 se deriva del M5.')
    ap.add_argument('--risk', type=float, default=0.01)
    ap.add_argument('--tp-r', type=float, default=2.0)
    ap.add_argument('--sl-buffer-pts', type=float, default=20.0)
    ap.add_argument('--point', type=float, default=0.00001)
    ap.add_argument('--win-start', type=int, default=1100)
    ap.add_argument('--win-end', type=int, default=1630)
    ap.add_argument('--touch-lookback', type=int, default=20)
    ap.add_argument('--min-touches', type=int, default=2)
    ap.add_argument('--retrace', type=float, default=0.90)
    ap.add_argument('--slope-m5-bars', type=int, default=3)
    ap.add_argument('--spread-pts', type=float, default=0.0)
    ap.add_argument('--slippage-pts', type=float, default=0.0)
    ap.add_argument('--start-capital', type=float, default=10000.0)
    a = ap.parse_args()

    h1 = load(a.h1_csv) if a.h1_csv else derive_h1(load_many(a.m5_csv))
    m5 = load_many(a.m5_csv)

    h1c = [r[4] for r in h1]
    h1e50 = ema_series(h1c, 50)
    h1e200 = ema_series(h1c, 200)
    h1_close_t = [r[0] + 3600 for r in h1]  # hora servidor: H1 cerrada al t+3600

    m5c = [r[4] for r in m5]
    m5e50 = ema_series(m5c, 50)
    m5e200 = ema_series(m5c, 200)

    def h1_bias(t):
        idx = bisect.bisect_right(h1_close_t, t) - 1
        if idx < 1 or not h1e50[idx] or not h1e200[idx] or not h1e50[idx - 1] or not h1e200[idx - 1]:
            return 0
        bull = (h1e50[idx] > h1e200[idx] and
                h1e50[idx] > h1e50[idx - 1] and h1e200[idx] > h1e200[idx - 1])
        bear = (h1e50[idx] < h1e200[idx] and
                h1e50[idx] < h1e50[idx - 1] and h1e200[idx] < h1e200[idx - 1])
        if bull:
            return 1
        if bear:
            return -1
        return 0

    n = len(m5)
    equity = a.start_capital
    peak = equity
    max_dd = 0.0
    pos = None
    trades = []
    equity_curve = []

    for i in range(n):
        e200 = m5e200[i]
        e50 = m5e50[i]
        if e200 is None or e50 is None:
            continue
        t = m5[i][0]

        if pos is not None:
            entry, sl, tp, rpts, d, cost = pos
            if d == 1:
                if m5[i][3] <= sl:
                    exit_price, result_pts = sl, (sl - entry) - cost
                elif m5[i][2] >= tp:
                    exit_price, result_pts = tp, (tp - entry) - cost
                else:
                    continue
            else:
                if m5[i][2] >= sl:
                    exit_price, result_pts = sl, (entry - sl) - cost
                elif m5[i][3] <= tp:
                    exit_price, result_pts = tp, (entry - tp) - cost
                else:
                    continue
            r_result = result_pts / rpts
            risk_usd = equity * a.risk
            pnl = risk_usd * r_result
            equity += pnl
            peak = max(peak, equity)
            max_dd = max(max_dd, peak - equity)
            trades[-1] += (t, exit_price, result_pts, r_result, pnl, equity, cost)
            equity_curve.append((len(trades), equity))
            pos = None
            continue

        if i < a.slope_m5_bars:
            continue
        if not in_window(t, a.win_start, a.win_end):
            continue
        d = h1_bias(t)
        if d == 0:
            continue

        align = (e50 - e200) * d > 0
        up = (m5e50[i] > m5e50[i - a.slope_m5_bars] and
              m5e200[i] > m5e200[i - a.slope_m5_bars])
        down = (m5e50[i] < m5e50[i - a.slope_m5_bars] and
                m5e200[i] < m5e200[i - a.slope_m5_bars])
        slope_ok = (up and d == 1) or (down and d == -1)
        if not (align and slope_ok):
            continue

        touches = 0
        j0 = max(0, i - a.touch_lookback)
        for j in range(j0, i):
            ej = m5e200[j]
            if ej is None:
                continue
            if d == 1 and m5[j][3] < ej and m5[j][4] > ej:
                touches += 1
            elif d == -1 and m5[j][2] > ej and m5[j][4] < ej:
                touches += 1
        if touches < a.min_touches:
            continue

        if i < 2:
            continue
        eA = m5e200[i - 1]
        oA, cA = m5[i - 1][1], m5[i - 1][4]
        cB, eB = m5[i][4], e200
        if eA is None or eB is None:
            continue
        if d == 1:
            if not (oA >= eA and cA < eA) or oA <= cA:
                continue
            body = oA - cA
            if cB <= eB:
                continue
            retraced = (cB - cA) / body
        else:
            if not (oA <= eA and cA > eA) or cA <= oA:
                continue
            body = cA - oA
            if cB >= eB:
                continue
            retraced = (cA - cB) / body
        if retraced < a.retrace:
            continue

        entry = cB
        sp = a.spread_pts if a.spread_pts > 0 else (m5[i][5] * a.point)
        cost = sp + 2.0 * a.slippage_pts * a.point
        buf = a.sl_buffer_pts * a.point
        lo2 = min(m5[i - 2][3], m5[i - 1][3])
        hi2 = max(m5[i - 2][2], m5[i - 1][2])
        if d == 1:
            sl = lo2 - buf
            if sl >= entry:
                continue
            rpts = entry - sl
            tp = entry + a.tp_r * rpts
        else:
            sl = hi2 + buf
            if sl <= entry:
                continue
            rpts = sl - entry
            tp = entry - a.tp_r * rpts
        if rpts <= 2.0 * a.point:
            continue

        idx_h = bisect.bisect_right(h1_close_t, t) - 1
        h1_slope50 = (h1e50[idx_h] - h1e50[idx_h - 1]) / h1e50[idx_h] if h1e50[idx_h] else 0.0
        h1_slope200 = (h1e200[idx_h] - h1e200[idx_h - 1]) / h1e200[idx_h] if h1e200[idx_h] else 0.0
        m5_slope50 = (e50 - m5e50[i - a.slope_m5_bars]) / e50 if e50 else 0.0
        m5_slope200 = (e200 - m5e200[i - a.slope_m5_bars]) / e200 if e200 else 0.0

        trades.append([t, 'L' if d == 1 else 'S', entry, sl, tp, rpts, retraced,
                       touches, h1_slope50, h1_slope200, m5_slope50, m5_slope200])
        pos = (entry, sl, tp, rpts, d, cost)

    # ---- reporte ----
    closed = trades
    RES_R, PNL, EQUITY, EXIT_T = 15, 16, 17, 12
    wins = sum(1 for x in closed if x[RES_R] is not None and x[RES_R] > 0)
    losses = sum(1 for x in closed if x[RES_R] is not None and x[RES_R] < 0)
    pnl_r = [x[RES_R] for x in closed if x[RES_R] is not None]
    gross_win = sum(x for x in pnl_r if x > 0)
    gross_loss = -sum(x for x in pnl_r if x < 0)
    n_trades = len(pnl_r)
    winrate = wins / n_trades if n_trades else 0.0
    expectancy = sum(pnl_r) / n_trades if n_trades else 0.0
    profit_factor = gross_win / gross_loss if gross_loss > 0 else float('inf')
    breakeven = 1.0 / (1.0 + a.tp_r)
    streak = best = 0
    worst = 0.0
    cur = 0
    for x in pnl_r:
        cur = cur + 1 if x > 0 else 0
        streak = max(streak, cur)
        best = max(best, x)
        worst = min(worst, x)
    days = (m5[-1][0] - m5[0][0]) / 86400.0
    fom = n_trades / days if days > 0 else 0.0
    monthly = {}
    for x in closed:
        if x[RES_R] is None:
            continue
        mm = datetime.fromtimestamp(x[EXIT_T], timezone.utc).strftime('%Y-%m')
        monthly.setdefault(mm, [0, 0.0])
        monthly[mm][0] += 1
        monthly[mm][1] += x[PNL]

    write_csv('trades.csv',
              ['time', 'dir', 'entry', 'sl', 'tp', 'r_pts', 'retraced',
               'touches', 'h1_slope50', 'h1_slope200', 'm5_slope50', 'm5_slope200',
               'exit_time', 'exit_price', 'result_pts', 'result_r', 'pnl_usd',
               'equity_after', 'cost_pts'],
              closed)
    write_csv('equity.csv', ['trade', 'equity'],
              [[x, y] for x, y in equity_curve])
    write_svg('equity.svg', [x for x, y in equity_curve], [y for x, y in equity_curve],
              'EMA200-PBR equity | %d trades | net $%.2f' % (n_trades, equity - a.start_capital))

    w_s = [x[RES_R] for x in closed if x[RES_R] is not None and x[RES_R] > 0]
    l_s = [x[RES_R] for x in closed if x[RES_R] is not None and x[RES_R] < 0]

    out = []
    src = a.m5_csv[0] if len(a.m5_csv) == 1 else ('%d archivos' % len(a.m5_csv))
    out.append('=' * 58)
    out.append('EMA200-PBR | %s | %d velas M5 | %.1f dias' % (src, n, days))
    out.append('=' * 58)
    out.append('Ventana servidor: %04d-%04d | TP %.1fR | SL buffer %g pts | riesgo %.1f%%' %
               (a.win_start, a.win_end, a.tp_r, a.sl_buffer_pts, a.risk * 100))
    out.append('')
    out.append('Trades cerrados : %d' % n_trades)
    out.append('Wins / Losses   : %d / %d' % (wins, losses))
    out.append('Winrate         : %.2f%%  (breakeven RR %.1f  = %.1f%%)' % (winrate * 100, a.tp_r, breakeven * 100))
    out.append('Avg win  (R)    : %+.3f%s' % (sum(w_s) / len(w_s) if w_s else 0.0,
                                              '   [%d samples]' % len(w_s) if not w_s else ''))
    out.append('Avg loss (R)    : %+.3f' % (sum(l_s) / len(l_s) if l_s else 0.0))
    out.append('Best  trade (R) : %+.2f' % best)
    out.append('Worst trade (R) : %+.2f' % worst)
    out.append('Profit factor   : %.3f' % profit_factor)
    out.append('EXPECTANCY      : %+.4f R/trade  (%+.2f $/trade)' %
               (expectancy, (sum(x[PNL] for x in closed) / n_trades) if n_trades else 0.0))
    out.append('')
    out.append('Trades/dia      : %.2f' % fom)
    out.append('Net profit      : %+.2f $  (start %s $)' % (equity - a.start_capital, format(a.start_capital, '.0f')))
    out.append('Final equity    : %.2f $' % equity)
    out.append('Max drawdown    : %.2f $  (%.2f%% de peak)' % (max_dd, max_dd / peak * 100 if peak else 0.0))
    out.append('Max win streak  : %d' % streak)
    out.append('')
    out.append('-- Calibracion de pendientes (media +/- desvio en senales) --')
    for label, idxv in (('H1 E50 slope ', 8), ('H1 E200 slope', 9),
                        ('M5 E50 slope ', 10), ('M5 E200 slope', 11)):
        vals_w = [x[idxv] for x in closed if x[RES_R] is not None and x[RES_R] > 0]
        vals_l = [x[idxv] for x in closed if x[RES_R] is not None and x[RES_R] < 0]
        def avg(v):
            return sum(v) / len(v) if v else 0.0
        out.append('%s | win %+1.2e  loss %+1.2e' % (label, avg(vals_w), avg(vals_l)))
    out.append('')
    out.append('-- Mensual --')
    out.append('%8s %6s %12s' % ('Mes', 'Trades', 'Net $'))
    for mm in sorted(monthly):
        out.append('%8s %6d %+12.2f' % (mm, monthly[mm][0], monthly[mm][1]))
    out.append('')
    if n_trades < 30:
        out.append('ATENCION: muestra pequena (<30 trades): la significancia es limitada.')
    if expectancy > 0 and winrate > breakeven:
        out.append('VIABILIDAD: positiva matematicamente en este periodo (winrate>breakeven y E>0).')
    elif expectancy > 0:
        out.append('VIABILIDAD: E>0 pero por costos/promedios, revisar winrate vs breakeven.')
    else:
        out.append('VIABILIDAD: NO positiva en este periodo (E<=0).')
    text = '\n'.join(out)
    print(text)
    with open('report.txt', 'w') as f:
        f.write(text + '\n')


if __name__ == '__main__':
    main()