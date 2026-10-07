#!/usr/bin/env python3
"""Backtester v2 de la estrategia EMA200-PBR (bias H1 -> rechazo M5).

Uso:
  python3 EMA200PBR_backtest.py EURUSD_M5.csv [--opciones]

Acepta CSV nativo de MT5 (tab + <DATE><TIME>) o el de ExportHistory.mq5 (; + epoch).
Si pasas varios M5, se fusionan. El H1 se deriva del propio M5 (no hace falta exportarlo).

Salidas:
  report.html   -> metricas + un grafico de velas SVG por trade (lo "ves" fisicamente)
  report.txt    -> metricas en texto
  trades.csv    -> detalle de cada operacion (pendientes incluidas, para calibrar)
  equity.csv / equity.svg -> curva de equity

Spec v2:
  Contexto H1: EMA50 vs EMA200 + pendiente 1 vela a favor (vela H1 ya cerrada).
  M5: E50/E200 alineadas a la tendencia + pendiente 3 velas a favor.
  >=2 toques a la E200 en las ultimas 20 velas (extremo atraviesa + cierra a favor).
  Entrada reject2: la vela A (i-1 o i-2) cierra contra la tendencia cruzando la E200,
     y la vela actual cierra a favor con cuerpo limpio (C>O en subida | C<O en bajada).
  Jornada completa L-V. SL = extremo 2 velas + buffer 20 pts, TP 2R, 1% riesgo,
  1 operacion a la vez. Costos: spread real + comision (--comm-pts).
"""

import argparse
import bisect
import calendar
import csv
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


def bar_step(rows):
    if len(rows) < 2:
        return 300
    d = [rows[i + 1][0] - rows[i][0] for i in range(min(500, len(rows) - 1))]
    d = [x for x in d if x > 0]
    return sorted(d)[len(d) // 2] if d else 300


def resample_5m(rows):
    """Agrupa velas de 1 min en M5 (velas alineadas al minuto multiplo de 5)."""
    out = []
    for t, o, h, l, c, sp in rows:
        key = t - (t % 300)
        if out and out[-1][0] == key:
            r = out[-1]
            r[2] = max(r[2], h)
            r[3] = min(r[3], l)
            r[4] = c
            r[5] = max(r[5], sp)
        else:
            out.append([key, o, h, l, c, sp])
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


def equity_svg(xs, ys, title):
    w, hh, pad = 1000, 420, 60
    xmin, xmax = min(xs), max(xs)
    ymin, ymax = min(ys), max(ys)
    if xmax == xmin:
        xmax += 1
    rng = (ymax - ymin) or 1.0

    def X(x): return pad + (x - xmin) / (xmax - xmin) * (w - 2 * pad)
    def Y(y): return hh - pad - (y - ymin) / rng * (hh - 2 * pad)

    pts = ' '.join('%.1f,%.1f' % (X(x), Y(y)) for x, y in zip(xs, ys))
    s = []
    s.append('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="100%%">' % (w, hh))
    s.append('<rect width="%d" height="%d" fill="#141414"/>' % (w, hh))
    s.append('<text x="%d" y="32" fill="#eee" font-family="Consolas,monospace" font-size="14">%s</text>' % (pad, title))
    s.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#555" stroke-width="1"/>' %
             (pad, Y(ymin), w - pad, Y(ymin)))
    s.append('<polyline points="%s" fill="none" stroke="#ffa500" stroke-width="2"/>' % pts)
    s.append('<text x="%d" y="%.1f" fill="#aaa" font-family="Consolas,monospace" font-size="11">$%.0f</text>' % (pad, Y(ymax) - 6, ymax))
    s.append('<text x="%d" y="%.1f" fill="#aaa" font-family="Consolas,monospace" font-size="11">$%.0f</text>' % (pad, Y(ymin) + 12, ymin))
    s.append('</svg>')
    return '\n'.join(s)


def candle_svg(w0, w1, ib, dx, m5, e200v, e50v, d, entry, sl, tp):
    """Renderiza una ventana de velas M5 con E200/E50 y los niveles del trade."""
    prices = [m5[j][2] for j in range(w0, w1)] + [m5[j][3] for j in range(w0, w1)]
    prices += [entry, sl, tp]
    amin, amax = min(prices), max(prices)
    rng = (amax - amin) or 1.0
    W, H, padl, padt = 460, 190, 8, 6

    def X(j): return padl + (j - w0 + 0.5) * dx
    def Y(p): return H - padt - (p - amin) / rng * (H - 2 * padt)

    s = []
    s.append('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%d" height="%d">' % (W, H, W, H))
    for j in range(w0, w1):
        o, h, l, c = m5[j][1], m5[j][2], m5[j][3], m5[j][4]
        col = '#26a69a' if c >= o else '#ef5350'
        x = X(j)
        s.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="1"/>' % (x, Y(h), x, Y(l), col))
        top, bot = Y(max(o, c)), Y(min(o, c))
        bh = max(bot - top, 1.0)
        s.append('<rect x="%.1f" y="%.1f" width="%d" height="%.1f" fill="%s"/>' % (x - 3, top, 6, bh, col))

    # polylines E200/E50 (rellenando huecos None al inicio)
    for arr, color in ((e200v, '#ffa500'), (e50v, '#4fc3f7')):
        prev_px = None
        prev_v = None
        parts = []
        for j in range(w0, w1):
            v = arr[j] if arr[j] is not None else prev_v
            if v is None:
                continue
            p, px = prev_v, prev_px
            prev_v, prev_px = v, X(j)
            if p is not None:
                parts.append('%.1f,%.1f %.1f,%.1f' % (px, Y(p), X(j), Y(v)))
        if parts:
            s.append('<polyline points="%s" fill="none" stroke="%s" stroke-width="1.2" stroke-dasharray="3,2"/>' %
                     (' '.join(parts), color))

    # lineas SL/TP
    for p, label, col in ((sl, 'SL', '#ef5350'), (tp, 'TP', '#26a69a')):
        Yp = Y(p)
        s.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="1" stroke-dasharray="4,3"/>' %
                 (padl, Yp, W - padl, Yp, col))
        s.append('<text x="%d" y="%.1f" fill="%s" font-family="Consolas,monospace" font-size="9">%s %s</text>' %
                 (W - padl, Yp - 2, col, label, format(p, '.5f')))

    # entrada: flecha en la vela ib
    colE = '#ffeb3b'
    xe = X(ib)
    ye = Y(entry)
    if d == 1:
        s.append('<polygon points="%.1f,%.1f %.1f,%.1f %.1f,%.1f" fill="%s"/>' % (xe - 5, ye + 7, xe + 5, ye + 7, xe, ye, colE))
    else:
        s.append('<polygon points="%.1f,%.1f %.1f,%.1f %.1f,%.1f" fill="%s"/>' % (xe - 5, ye - 7, xe + 5, ye - 7, xe, ye, colE))
    s.append('</svg>')
    return '\n'.join(s)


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
    ap.add_argument('--win-start', type=int, default=0)
    ap.add_argument('--win-end', type=int, default=2400)
    ap.add_argument('--touch-lookback', type=int, default=20)
    ap.add_argument('--min-touches', type=int, default=2)
    ap.add_argument('--a-gap', type=int, default=2, help='velas atras para la vela A (1 o 2)')
    ap.add_argument('--min-gap-bars', type=int, default=2,
                    help='barras minimas entre entradas del mismo tinglado')
    ap.add_argument('--slope-m5-bars', type=int, default=3)
    ap.add_argument('--spread-pts', type=float, default=0.0)
    ap.add_argument('--comm-pts', type=float, default=5.0,
                    help='comision por trade en puntos (0.5 USD en 0.10 lote = 5 pts)')
    ap.add_argument('--slippage-pts', type=float, default=0.0)
    ap.add_argument('--chart-bars', type=int, default=40, help='velas antes/despues de la entrada en el grafico')
    ap.add_argument('--start-capital', type=float, default=10000.0)
    a = ap.parse_args()

    m5_in = load_many(a.m5_csv)
    agg = ''
    if bar_step(m5_in) < 90:
        m5 = resample_5m(m5_in)
        agg = ' (M1->M5 por resample)'
    else:
        m5 = m5_in
    h1 = load(a.h1_csv) if a.h1_csv else derive_h1(m5)

    h1c = [r[4] for r in h1]
    h1e50 = ema_series(h1c, 50)
    h1e200 = ema_series(h1c, 200)
    h1_close_t = [r[0] + 3600 for r in h1]

    m5c = [r[4] for r in m5]
    m5e50 = ema_series(m5c, 50)
    m5e200 = ema_series(m5c, 200)
    times = [r[0] for r in m5]

    def h1_bias(t):
        idx = bisect.bisect_right(h1_close_t, t) - 1
        if idx < 1 or not h1e50[idx] or not h1e200[idx] or not h1e50[idx - 1] or not h1e200[idx - 1]:
            return 0
        bull = (h1e50[idx] > h1e200[idx] and
                h1e50[idx] > h1e50[idx - 1] and h1e200[idx] > h1e200[idx - 1])
        bear = (h1e50[idx] < h1e200[idx] and
                h1e50[idx] < h1e50[idx - 1] and h1e200[idx] < h1e200[idx - 1])
        return 1 if bull else (-1 if bear else 0)

    n = len(m5)
    equity = a.start_capital
    peak = equity
    max_dd = 0.0
    pos = None
    trades = []
    equity_curve = []
    last_entry_i = -1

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
                    if i == n - 1:
                        exit_price, result_pts = m5[i][4], (m5[i][4] - entry) - cost
                    else:
                        continue
            else:
                if m5[i][2] >= sl:
                    exit_price, result_pts = sl, (entry - sl) - cost
                elif m5[i][3] <= tp:
                    exit_price, result_pts = tp, (entry - tp) - cost
                else:
                    if i == n - 1:
                        exit_price, result_pts = m5[i][4], (entry - m5[i][4]) - cost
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

        if i < a.slope_m5_bars or i < 2:
            continue
        if not in_window(t, a.win_start, a.win_end):
            continue
        d = h1_bias(t)
        if d == 0:
            continue

        if (e50 - e200) * d <= 0:
            continue
        up = (m5e50[i] > m5e50[i - a.slope_m5_bars] and
              m5e200[i] > m5e200[i - a.slope_m5_bars])
        down = (m5e50[i] < m5e50[i - a.slope_m5_bars] and
                m5e200[i] < m5e200[i - a.slope_m5_bars])
        if not ((up and d == 1) or (down and d == -1)):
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
        if last_entry_i >= 0 and i - last_entry_i <= a.min_gap_bars:
            continue

        cB = m5[i][4]
        eB = e200
        a_bar = None
        a_gap = 0
        for k in range(1, a.a_gap + 1):
            j = i - k
            eA = m5e200[j]
            if not eA:
                continue
            if d == 1 and m5[j][4] < eA and cB > eB and cB > m5[i][1]:
                a_bar, a_gap = j, k
                break
            if d == -1 and m5[j][4] > eA and cB < eB and cB < m5[i][1]:
                a_bar, a_gap = j, k
                break
        if a_bar is None:
            continue

        entry = cB
        sp = a.spread_pts if a.spread_pts > 0 else (m5[i][5] * a.point)
        cost = sp + a.comm_pts * a.point + 2.0 * a.slippage_pts * a.point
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

        trades.append([t, 'L' if d == 1 else 'S', entry, sl, tp, rpts, a_gap, touches,
                       h1_slope50, h1_slope200, m5_slope50, m5_slope200, i, a_bar])
        pos = (entry, sl, tp, rpts, d, cost)
        last_entry_i = i

    # ---- reporte ----
    closed = trades
    ENTRY_I, A_I = 12, 13
    EXIT_T, EXIT_PX, RES_PTS, RES_R, PNL, EQUITY, COST = 14, 15, 16, 17, 18, 19, 20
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

    w_s = [x[RES_R] for x in closed if x[RES_R] is not None and x[RES_R] > 0]
    l_s = [x[RES_R] for x in closed if x[RES_R] is not None and x[RES_R] < 0]

    src = a.m5_csv[0] if len(a.m5_csv) == 1 else ('%d archivos' % len(a.m5_csv))
    out = []
    out.append('=' * 58)
    out.append('EMA200-PBR v2 | %s%s | %d velas M5 | %.1f dias' % (src, agg, n, days))
    out.append('=' * 58)
    out.append('Jornada %04d-%04d | TP %.1fR | SL buf %g pts | riesgo %.1f%% | comm %g pts' %
               (a.win_start, a.win_end, a.tp_r, a.sl_buffer_pts, a.risk * 100, a.comm_pts))
    out.append('')
    out.append('Trades cerrados : %d' % n_trades)
    out.append('Wins / Losses   : %d / %d' % (wins, losses))
    out.append('Winrate         : %.2f%%  (breakeven RR %.1f = %.1f%%)' % (winrate * 100, a.tp_r, breakeven * 100))
    out.append('Avg win  (R)    : %+.3f%s' % (sum(w_s) / len(w_s) if w_s else 0.0,
                                              '   [%d samples]' % len(w_s) if not w_s else ''))
    out.append('Avg loss (R)    : %+.3f' % (sum(l_s) / len(l_s) if l_s else 0.0))
    out.append('Best  trade (R) : %+.2f' % best)
    out.append('Worst trade (R) : %+.2f' % worst)
    out.append('Profit factor   : %.3f' % profit_factor)
    out.append('EXPECTANCY      : %+.4f R/trade  (%+.2f $/trade)' %
               (expectancy, (sum(x[PNL] for x in closed) / n_trades) if n_trades else 0.0))
    out.append('')
    out.append('Trades/dia      : %.3f  (~%.1f/mes)' % (fom, fom * 30.4))
    out.append('Net profit      : %+.2f $  (start %s $)' % (equity - a.start_capital, format(a.start_capital, '.0f')))
    out.append('Final equity    : %.2f $' % equity)
    out.append('Max drawdown    : %.2f $  (%.2f%% de peak)' % (max_dd, max_dd / peak * 100 if peak else 0.0))
    out.append('Max win streak  : %d' % streak)
    out.append('')
    out.append('-- Calibracion de pendientes (media en senales) --')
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
        out.append('ATENCION: muestra pequena (<30 trades): significancia limitada.')
    if expectancy > 0 and winrate > breakeven:
        out.append('VIABILIDAD: positiva matematicamente en este periodo (winrate > breakeven y E > 0).')
    elif expectancy > 0:
        out.append('VIABILIDAD: E>0 por promedio; winrate vs breakeven no alcanza. Revisar promedios.')
    else:
        out.append('VIABILIDAD: NO positiva en este periodo (E<=0).')
    text = '\n'.join(out)
    print(text)
    with open('report.txt', 'w') as f:
        f.write(text + '\n')

    write_csv('trades.csv',
              ['time', 'dir', 'entry', 'sl', 'tp', 'r_pts', 'a_gap', 'touches',
               'h1_slope50', 'h1_slope200', 'm5_slope50', 'm5_slope200',
               'entry_idx', 'a_bar_idx', 'exit_time', 'exit_price', 'result_pts',
               'result_r', 'pnl_usd', 'equity_after', 'cost_pts'],
              closed)
    write_csv('equity.csv', ['trade', 'equity'],
              [[x, y] for x, y in equity_curve])

    # ---- report.html ----
    eq_svg = equity_svg([x for x, y in equity_curve], [y for x, y in equity_curve],
                        'Equity | %d trades | net $%.2f' % (n_trades, equity - a.start_capital))
    with open('equity.svg', 'w') as f:
        f.write(eq_svg + '\n')
    svg_cards = []
    for k, x in enumerate(closed, 1):
        ib = x[ENTRY_I]
        exit_i = bisect.bisect_left(times, x[EXIT_T]) if x[EXIT_T] is not None else n - 1
        w0 = max(0, ib - a.chart_bars)
        w1 = min(n, max(ib + a.chart_bars, exit_i + 2))
        dx = 444.0 / max(1, w1 - w0)
        svg = candle_svg(w0, w1, ib, dx, m5, m5e200, m5e50,
                         (1 if x[1] == 'L' else -1), x[2], x[3], x[4])
        dt = datetime.fromtimestamp(x[0], timezone.utc).strftime('%Y-%m-%d %H:%M')
        res = ('%.2f R' % x[RES_R]) if x[RES_R] is not None else 'abierta'
        col = '#26a69a' if (x[RES_R] is not None and x[RES_R] > 0) else ('#ef5350' if x[RES_R] is not None else '#aaa')
        card = ('<div class="c"><div class="h"><b>#%d</b> %s %s | E %s → '
                '<b style="color:%s">%s</b> | %+.2f $ | toques %d (A t-%d) | SL %s | TP %s</div>%s</div>'
                % (k, dt, 'BUY' if x[1] == 'L' else 'SELL', format(x[2], '.5f'),
                   col, res, x[PNL] if x[PNL] is not None else 0.0, x[7], x[6],
                   format(x[3], '.5f'), format(x[4], '.5f'), svg))
        svg_cards.append(card)

    html = []
    html.append('<!doctype html><html><head><meta charset="utf-8"><title>EMA200-PBR v2</title>')
    html.append('<style>'
                'body{background:#0d1117;color:#ddd;font-family:Consolas,monospace;margin:16px;}'
                'h1{color:#ffa500;font-size:18px;}'
                '.stats{display:inline-block;background:#161b22;border:1px solid #30363d;'
                'border-radius:8px;padding:10px 14px;margin:4px;}'
                '.grid{display:flex;flex-wrap:wrap;gap:12px;margin-top:14px;}'
                '.c{background:#161b22;border:1px solid #30363d;border-radius:8px;padding:8px;}'
                '.h{font-size:11px;margin-bottom:4px;color:#bbb;white-space:nowrap;}'
                '.h b{color:#eee;}'
                '</style></head><body>')
    html.append('<h1>EMA200-PBR v2 &mdash; rechazo M5 con bias H1 (revisión de señales)</h1>')
    html.append('<div>')
    for label, val in [('Trades', n_trades), ('Winrate', '%.1f%%' % (winrate * 100)),
                       ('Expectancy', '%+.3f R' % expectancy),
                       ('Profit factor', '%.2f' % profit_factor),
                       ('Net', '%+.0f $' % (equity - a.start_capital)),
                       ('Frecuencia', '~%.1f/mes' % (fom * 30.4)),
                       ('Max DD', '%.0f $' % max_dd)]:
        html.append('<span class="stats">%s: <b>%s</b></span>' % (label, val))
    html.append('</div>')
    html.append(eq_svg)
    html.append('<div class="grid">' + ''.join(svg_cards))
    html.append('</div></body></html>')
    with open('report.html', 'w') as f:
        f.write('\n'.join(html))


if __name__ == '__main__':
    main()