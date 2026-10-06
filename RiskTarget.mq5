//+------------------------------------------------------------------+
//|                                              RiskTarget.mq5       |
//|            Risk/Objetivo por $ o % con lineas Entry/SL/TP          |
//+------------------------------------------------------------------+
#property copyright "Braiidev"
#property version   "1.00"
#property indicator_chart_window
#property indicator_plots 0
#property description "RiskTarget: lineas Entry/SL/TP con riesgo fijo ($ o %) y objetivo en R."
#property description "Modo Seguimiento: las lineas siguen al precio (Bid/Ask segun direccion)."
#property description "Modo Fijo: Entry anclada; arrastrar Entry mueve SL+TP juntos; SL/TP son autonomos."

input group "--- RiskTarget Panel ---"
input int    InpX          = 10;
input int    InpY          = 120;
input double InpRiskPct    = 1.0;
input double InpSlPips     = 50.0;
input double InpTpMult     = 2.0;
input double InpSlMinPips  = 50.0;

#define PREFIX "RT_"
#define SETTINGS_FILE "RiskTarget_settings.txt"

//--- Panel objects
#define O_BG   PREFIX "BG"
#define O_CL   PREFIX "CL"
#define O_ACT  PREFIX "ACT"
#define O_BA   PREFIX "BA"
#define O_BB   PREFIX "BB"
#define O_BC   PREFIX "BC"
#define O_LIV  PREFIX "LIV"
#define O_FIX  PREFIX "FIX"
#define O_BUY  PREFIX "BUY"
#define O_SEL  PREFIX "SEL"
#define O_LSL  PREFIX "LSL"
#define O_LTP  PREFIX "LTP"
#define O_LLT  PREFIX "LLT"
#define O_LR   PREFIX "LR"
#define O_RV   PREFIX "RV"
#define I1     PREFIX "I1"
#define I2     PREFIX "I2"
#define I3     PREFIX "I3"

#define E_SLCT PREFIX "SL%"
#define E_SLUS PREFIX "SL$"
#define E_SLPP PREFIX "SLP"
#define E_TPCT PREFIX "TP%"
#define E_TPUS PREFIX "TP$"
#define E_TPPP PREFIX "TPP"
#define E_LOT  PREFIX "LOT"

//--- Chart lines
#define O_EN   PREFIX "EN"
#define O_SL   PREFIX "SL"
#define O_TP   PREFIX "TP"
#define O_TE   PREFIX "TE"
#define O_TSL  PREFIX "TS"
#define O_TTP  PREFIX "TT"

#define BLOCK_LOT   0
#define BLOCK_SL    1
#define BLOCK_RISK  2

#define C00  8
#define C01  50
#define C02  102
#define C03  162
#define R0   9
#define R1   31
#define R2   53
#define R3   75
#define R4   97
#define R5   119
#define R6   141
#define R7   163
#define PW   300
#define PH   186
#define BH   18

#define C_BG    C'47,47,47'
#define C_OFF   clrDimGray
#define C_ON    clrDarkOrange
#define C_ENTRY clrDarkGray
#define C_SL    clrCrimson
#define C_TP    clrLimeGreen
#define C_WARN  clrOrangeRed
#define C_WH    clrWhite

struct State {
   bool   power;
   bool   live;
   bool   buy;
   bool   collapse;
   int    block;
   int    risk_src;
   double risk_pct;
   double risk_usd;
   double sl_pip;
   double sl_ovr;
   double tp_pip;
   double r;
   double tp_ovr;
   double lot;
   double min_pips;
   double en;
   double sl;
   double tp;
   double sl_dist;
   double reward;
   double tp_pct;
   string warn;
   bool   sync;
   bool   dirty;
   double last_bid;
} g;

long   g_chart = 0;
string g_sym;
int    g_digits;
double g_point;
double g_tick_val;
double g_tick_sz;

string g_pn[];
int    g_px[];
int    g_py[];

//==================================================
//| Helpers numericos                              |
//==================================================
double PipSize()
{
   return (g_digits == 5 || g_digits == 3) ? 10.0 * g_point : g_point;
}

double PipsOf(double dist)
{
   double pz = PipSize();
   if(pz <= 0) return 0;
   return dist / pz;
}

double PipsPrice(double pip)
{
   return pip * PipSize();
}

double StepL(double lots)
{
   double step = SymbolInfoDouble(g_sym, SYMBOL_VOLUME_STEP);
   double min  = SymbolInfoDouble(g_sym, SYMBOL_VOLUME_MIN);
   double max  = SymbolInfoDouble(g_sym, SYMBOL_VOLUME_MAX);
   if(step > 0) lots = MathFloor(lots / step) * step;
   if(lots < min) lots = min;
   if(lots > max) lots = max;
   return NormalizeDouble(lots, 2);
}

double RiskLots(double amount, double dist)
{
   if(dist <= 0 || g_tick_sz <= 0 || g_tick_val <= 0) return 0;
   double per_lot = (dist / g_tick_sz) * g_tick_val;
   if(per_lot <= 0) return 0;
   return StepL(amount / per_lot);
}

double DistForRisk(double amount, double lots)
{
   if(lots <= 0 || g_tick_sz <= 0 || g_tick_val <= 0) return 0;
   return (amount / (g_tick_val * lots)) * g_tick_sz;
}

double UsdForSlot(double dist, double lots)
{
   if(dist <= 0 || g_tick_sz <= 0 || g_tick_val <= 0) return 0;
   return (dist / g_tick_sz) * g_tick_val * lots;
}

int PriceToY(double price)
{
   double pmax = ChartGetDouble(g_chart, CHART_PRICE_MAX, 0);
   double pmin = ChartGetDouble(g_chart, CHART_PRICE_MIN, 0);
   int h = (int)ChartGetInteger(g_chart, CHART_HEIGHT_IN_PIXELS, 0);
   if(pmax <= pmin) return 0;
   return (int)((pmax - price) / (pmax - pmin) * h);
}

//==================================================
//| Objetos UI                                     |
//==================================================
void Btn(string n, string txt, int x, int y, int w, int h, color c)
{
   ObjectSetInteger(g_chart, n, OBJPROP_XDISTANCE, x);
   ObjectSetInteger(g_chart, n, OBJPROP_YDISTANCE, y);
   ObjectSetInteger(g_chart, n, OBJPROP_XSIZE, w);
   ObjectSetInteger(g_chart, n, OBJPROP_YSIZE, h);
   ObjectSetString(g_chart, n, OBJPROP_TEXT, txt);
   ObjectSetInteger(g_chart, n, OBJPROP_COLOR, C_WH);
   ObjectSetInteger(g_chart, n, OBJPROP_BGCOLOR, c);
   ObjectSetInteger(g_chart, n, OBJPROP_BORDER_COLOR, c);
   ObjectSetInteger(g_chart, n, OBJPROP_BORDER_TYPE, BORDER_FLAT);
   ObjectSetInteger(g_chart, n, OBJPROP_FONTSIZE, 9);
   ObjectSetInteger(g_chart, n, OBJPROP_SELECTABLE, false);
   ObjectSetInteger(g_chart, n, OBJPROP_CORNER, CORNER_LEFT_UPPER);
   ObjectSetInteger(g_chart, n, OBJPROP_BACK, false);
   ObjectSetInteger(g_chart, n, OBJPROP_ZORDER, 99999);
   ObjectSetString(g_chart, n, OBJPROP_FONT, "Consolas");
}

void Lbl(string n, string txt, int x, int y, color c, int fs=9)
{
   ObjectSetInteger(g_chart, n, OBJPROP_XDISTANCE, x);
   ObjectSetInteger(g_chart, n, OBJPROP_YDISTANCE, y);
   ObjectSetString(g_chart, n, OBJPROP_TEXT, txt);
   ObjectSetInteger(g_chart, n, OBJPROP_COLOR, c);
   ObjectSetInteger(g_chart, n, OBJPROP_FONTSIZE, fs);
   ObjectSetInteger(g_chart, n, OBJPROP_CORNER, CORNER_LEFT_UPPER);
   ObjectSetInteger(g_chart, n, OBJPROP_BACK, false);
   ObjectSetInteger(g_chart, n, OBJPROP_SELECTABLE, false);
   ObjectSetInteger(g_chart, n, OBJPROP_ZORDER, 99999);
   ObjectSetString(g_chart, n, OBJPROP_FONT, "Consolas");
}

void Edit(string n, string txt, int x, int y, int w, int h)
{
   ObjectSetInteger(g_chart, n, OBJPROP_XDISTANCE, x);
   ObjectSetInteger(g_chart, n, OBJPROP_YDISTANCE, y);
   ObjectSetInteger(g_chart, n, OBJPROP_XSIZE, w);
   ObjectSetInteger(g_chart, n, OBJPROP_YSIZE, h);
   ObjectSetString(g_chart, n, OBJPROP_TEXT, txt);
   ObjectSetInteger(g_chart, n, OBJPROP_COLOR, C_WH);
   ObjectSetInteger(g_chart, n, OBJPROP_BGCOLOR, clrBlack);
   ObjectSetInteger(g_chart, n, OBJPROP_BORDER_COLOR, C'80,80,80');
   ObjectSetInteger(g_chart, n, OBJPROP_FONTSIZE, 9);
   ObjectSetInteger(g_chart, n, OBJPROP_CORNER, CORNER_LEFT_UPPER);
   ObjectSetInteger(g_chart, n, OBJPROP_READONLY, false);
   ObjectSetInteger(g_chart, n, OBJPROP_SELECTABLE, false);
   ObjectSetInteger(g_chart, n, OBJPROP_BACK, false);
   ObjectSetInteger(g_chart, n, OBJPROP_ZORDER, 99999);
   ObjectSetString(g_chart, n, OBJPROP_FONT, "Consolas");
   ObjectSetInteger(g_chart, n, OBJPROP_ALIGN, ALIGN_CENTER);
}

void HLine(string n, double price, color c, ENUM_LINE_STYLE style, int width, string tip="")
{
   if(ObjectFind(g_chart, n) < 0) {
      ObjectCreate(g_chart, n, OBJ_HLINE, 0, 0, 0);
      ObjectSetInteger(g_chart, n, OBJPROP_SELECTABLE, true);
      ObjectSetInteger(g_chart, n, OBJPROP_SELECTED, false);
      ObjectSetInteger(g_chart, n, OBJPROP_HIDDEN, false);
      ObjectSetInteger(g_chart, n, OBJPROP_BACK, false);
      ObjectSetInteger(g_chart, n, OBJPROP_ZORDER, 99998);
      ObjectSetInteger(g_chart, n, OBJPROP_STYLE, style);
      ObjectSetInteger(g_chart, n, OBJPROP_WIDTH, width);
   }
   ObjectSetDouble(g_chart, n, OBJPROP_PRICE, 0, price);
   ObjectSetInteger(g_chart, n, OBJPROP_COLOR, c);
   ObjectSetString(g_chart, n, OBJPROP_TOOLTIP, tip);
}

void Del(string n)
{
   ObjectDelete(g_chart, n);
}

//==================================================
//| Panel                                          |
//==================================================
void PushItem(string n, int x, int y)
{
   int len = ArraySize(g_pn);
   ArrayResize(g_pn, len + 1);
   ArrayResize(g_px, len + 1);
   ArrayResize(g_py, len + 1);
   g_pn[len] = n;
   g_px[len] = InpX + x;
   g_py[len] = InpY + y;
}

void CreatePanel()
{
   int px = InpX;

   ArrayResize(g_pn, 0);
   ArrayResize(g_px, 0);
   ArrayResize(g_py, 0);

   ObjectCreate(g_chart, O_BG, OBJ_RECTANGLE_LABEL, 0, 0, 0);
   ObjectSetInteger(g_chart, O_BG, OBJPROP_XDISTANCE, px);
   ObjectSetInteger(g_chart, O_BG, OBJPROP_YDISTANCE, InpY);
   ObjectSetInteger(g_chart, O_BG, OBJPROP_XSIZE, PW);
   ObjectSetInteger(g_chart, O_BG, OBJPROP_YSIZE, PH);
   ObjectSetInteger(g_chart, O_BG, OBJPROP_BGCOLOR, C_BG);
   ObjectSetInteger(g_chart, O_BG, OBJPROP_BORDER_COLOR, C'100,100,100');
   ObjectSetInteger(g_chart, O_BG, OBJPROP_BORDER_TYPE, BORDER_RAISED);
   ObjectSetInteger(g_chart, O_BG, OBJPROP_BACK, false);
   ObjectSetInteger(g_chart, O_BG, OBJPROP_ZORDER, 99999);
   ObjectSetInteger(g_chart, O_BG, OBJPROP_CORNER, CORNER_LEFT_UPPER);

   ObjectCreate(g_chart, O_ACT, OBJ_BUTTON, 0, 0, 0);
   Btn(O_ACT, "Act", C00, R0, 36, BH, g.power ? C_ON : C_OFF);
   ObjectCreate(g_chart, O_BA, OBJ_BUTTON, 0, 0, 0);
   Btn(O_BA, "A", C00 + 40, R0, 24, BH, g.block == BLOCK_LOT ? C_ON : C_OFF);
   ObjectCreate(g_chart, O_BB, OBJ_BUTTON, 0, 0, 0);
   Btn(O_BB, "B", C00 + 68, R0, 24, BH, g.block == BLOCK_SL ? C_ON : C_OFF);
   ObjectCreate(g_chart, O_BC, OBJ_BUTTON, 0, 0, 0);
   Btn(O_BC, "C", C00 + 96, R0, 24, BH, g.block == BLOCK_RISK ? C_ON : C_OFF);
   ObjectCreate(g_chart, O_CL, OBJ_BUTTON, 0, 0, 0);
   Btn(O_CL, "-", PW - 28, R0, 24, BH, C_OFF);

   ObjectCreate(g_chart, O_LIV, OBJ_BUTTON, 0, 0, 0);
   Btn(O_LIV, "Live", C00, R1, 38, BH, g.live ? C_ON : C_OFF);
   ObjectCreate(g_chart, O_FIX, OBJ_BUTTON, 0, 0, 0);
   Btn(O_FIX, "Fix", C00 + 42, R1, 38, BH, g.live ? C_OFF : C_ON);
   ObjectCreate(g_chart, O_BUY, OBJ_BUTTON, 0, 0, 0);
   Btn(O_BUY, "Buy", C00 + 88, R1, 40, BH, g.buy ? C_ON : C_OFF);
   ObjectCreate(g_chart, O_SEL, OBJ_BUTTON, 0, 0, 0);
   Btn(O_SEL, "Sell", C01 + 88, R1, 40, BH, g.buy ? C_OFF : C_ON);

   ObjectCreate(g_chart, O_LSL, OBJ_LABEL, 0, 0, 0);
   Lbl(O_LSL, "SL", C00, R2 + 3, C_WH);
   ObjectCreate(g_chart, E_SLCT, OBJ_EDIT, 0, 0, 0);
   Edit(E_SLCT, DoubleToString(g.risk_pct, 1), C01, R2, 48, BH);
   ObjectSetString(g_chart, E_SLCT, OBJPROP_TOOLTIP, "Riesgo SL en % del balance");
   ObjectCreate(g_chart, E_SLUS, OBJ_EDIT, 0, 0, 0);
   Edit(E_SLUS, DoubleToString(g.risk_usd, 0), C02, R2, 56, BH);
   ObjectSetString(g_chart, E_SLUS, OBJPROP_TOOLTIP, "Riesgo SL en $ de la cuenta");
   ObjectCreate(g_chart, E_SLPP, OBJ_EDIT, 0, 0, 0);
   Edit(E_SLPP, DoubleToString(g.sl_pip, 1), C03, R2, 58, BH);
   ObjectSetString(g_chart, E_SLPP, OBJPROP_TOOLTIP, "Distancia SL en pips (min fijado)");

   ObjectCreate(g_chart, O_LTP, OBJ_LABEL, 0, 0, 0);
   Lbl(O_LTP, "TP", C00, R3 + 3, C_WH);
   ObjectCreate(g_chart, E_TPCT, OBJ_EDIT, 0, 0, 0);
   Edit(E_TPCT, DoubleToString(g.tp_pct, 1), C01, R3, 48, BH);
   ObjectSetString(g_chart, E_TPCT, OBJPROP_TOOLTIP, "Objetivo en % del balance");
   ObjectCreate(g_chart, E_TPUS, OBJ_EDIT, 0, 0, 0);
   Edit(E_TPUS, DoubleToString(g.reward, 0), C02, R3, 56, BH);
   ObjectSetString(g_chart, E_TPUS, OBJPROP_TOOLTIP, "Objetivo en $ de la cuenta");
   ObjectCreate(g_chart, E_TPPP, OBJ_EDIT, 0, 0, 0);
   Edit(E_TPPP, DoubleToString(g.tp_pip, 1), C03, R3, 58, BH);
   ObjectSetString(g_chart, E_TPPP, OBJPROP_TOOLTIP, "Distancia TP en pips");

   ObjectCreate(g_chart, O_LLT, OBJ_LABEL, 0, 0, 0);
   Lbl(O_LLT, "Lote", C00, R4 + 3, C_WH);
   ObjectCreate(g_chart, E_LOT, OBJ_EDIT, 0, 0, 0);
   Edit(E_LOT, "0.00", C01, R4, 72, BH);
   ObjectSetString(g_chart, E_LOT, OBJPROP_TOOLTIP, "Lote (en B/C es input; en A se calcula)");
   ObjectCreate(g_chart, O_LR, OBJ_LABEL, 0, 0, 0);
   Lbl(O_LR, "R", C01 + 80, R4 + 3, C_WH);
   ObjectCreate(g_chart, O_RV, OBJ_LABEL, 0, 0, 0);
   Lbl(O_RV, "2.0", C01 + 100, R4 + 3, C_ON);

   ObjectCreate(g_chart, I1, OBJ_LABEL, 0, 0, 0);
   Lbl(I1, "", C00, R5 + 1, C_WH, 8);
   ObjectCreate(g_chart, I2, OBJ_LABEL, 0, 0, 0);
   Lbl(I2, "", C00, R6 + 1, C_WH, 8);
   ObjectCreate(g_chart, I3, OBJ_LABEL, 0, 0, 0);
   Lbl(I3, "", C00, R7 + 1, C_WH, 8);

   PushItem(O_BG, 0, 0);
   PushItem(O_ACT, C00, R0);
   PushItem(O_BA, C00 + 40, R0);
   PushItem(O_BB, C00 + 68, R0);
   PushItem(O_BC, C00 + 96, R0);
   PushItem(O_CL, PW - 28, R0);
   PushItem(O_LIV, C00, R1);
   PushItem(O_FIX, C00 + 42, R1);
   PushItem(O_BUY, C00 + 88, R1);
   PushItem(O_SEL, C01 + 88, R1);
   PushItem(O_LSL, C00, R2 + 3);
   PushItem(E_SLCT, C01, R2);
   PushItem(E_SLUS, C02, R2);
   PushItem(E_SLPP, C03, R2);
   PushItem(O_LTP, C00, R3 + 3);
   PushItem(E_TPCT, C01, R3);
   PushItem(E_TPUS, C02, R3);
   PushItem(E_TPPP, C03, R3);
   PushItem(O_LLT, C00, R4 + 3);
   PushItem(E_LOT, C01, R4);
   PushItem(O_LR, C01 + 80, R4 + 3);
   PushItem(O_RV, C01 + 100, R4 + 3);
   PushItem(I1, C00, R5 + 1);
   PushItem(I2, C00, R6 + 1);
   PushItem(I3, C00, R7 + 1);
}

void SetCollapse()
{
   bool show = !g.collapse;
   for(int i = 0; i < ArraySize(g_pn); i++) {
      if(g_pn[i] == O_CL) continue;
      ObjectSetInteger(g_chart, g_pn[i], OBJPROP_XDISTANCE, show ? g_px[i] : -1000);
      ObjectSetInteger(g_chart, g_pn[i], OBJPROP_YDISTANCE, show ? g_py[i] : -1000);
   }
   Btn(O_CL, g.collapse ? "+" : "-", show ? PW - 28 : 0, show ? R0 : 0, 24, BH, C_OFF);
}

void CreateLines()
{
   HLine(O_EN, g.en, C_ENTRY, STYLE_DOT, 1, "Entry (arrastrar en Fix)");
   HLine(O_SL, g.sl, C_SL, STYLE_DASH, 2, "Stop Loss");
   HLine(O_TP, g.tp, C_TP, STYLE_DASH, 2, "Take Profit");
   ObjectCreate(g_chart, O_TE, OBJ_LABEL, 0, 0, 0);
   Lbl(O_TE, "", 0, 0, C_ENTRY, 8);
   ObjectCreate(g_chart, O_TSL, OBJ_LABEL, 0, 0, 0);
   Lbl(O_TSL, "", 0, 0, C_SL, 8);
   ObjectCreate(g_chart, O_TTP, OBJ_LABEL, 0, 0, 0);
   Lbl(O_TTP, "", 0, 0, C_TP, 8);
}

void DelLines()
{
   Del(O_EN); Del(O_SL); Del(O_TP);
   Del(O_TE); Del(O_TSL); Del(O_TTP);
}

void DelAll()
{
   int total = ObjectsTotal(0);
   for(int i = total - 1; i >= 0; i--) {
      string name = ObjectName(0, i);
      if(StringFind(name, PREFIX) == 0)
         ObjectDelete(0, name);
   }
}

//==================================================
//| Calculo y dibujo                              |
//==================================================
void Calc()
{
   if(g.en <= 0 || g.min_pips <= 0) return;

   double bal = AccountInfoDouble(ACCOUNT_BALANCE);
   g_tick_val = SymbolInfoDouble(g_sym, SYMBOL_TRADE_TICK_VALUE);
   g_tick_sz  = SymbolInfoDouble(g_sym, SYMBOL_TRADE_TICK_SIZE);

   double min_dist = PipsPrice(g.min_pips);
   double risk = 0;

   //--- Determina la distancia efectiva del SL
   double dist_sl = 0;
   if(g.sl_pip < g.min_pips) g.sl_pip = g.min_pips;
   double nominal = PipsPrice(g.sl_pip);
   if(g.block == BLOCK_SL) {
      risk = (g.risk_src == 0) ? bal * g.risk_pct / 100.0 : g.risk_usd;
      dist_sl = DistForRisk(risk, g.lot);
      if(dist_sl < min_dist) dist_sl = min_dist;
   } else if(g.sl_ovr > 0) {
      dist_sl = MathAbs(g.en - g.sl_ovr);
      if(dist_sl < min_dist) { dist_sl = min_dist; g.sl_ovr = 0; }
   } else {
      dist_sl = nominal;
      if(dist_sl < min_dist) dist_sl = min_dist;
   }
   g.sl_dist = dist_sl;

   //--- Resolucion por bloque
   double lot = g.lot;
   switch(g.block) {
      case BLOCK_LOT:
         risk = (g.risk_src == 0) ? bal * g.risk_pct / 100.0 : g.risk_usd;
         lot = RiskLots(risk, dist_sl);
         break;
      case BLOCK_SL:
         risk = (g.risk_src == 0) ? bal * g.risk_pct / 100.0 : g.risk_usd;
         break;
      case BLOCK_RISK:
         risk = UsdForSlot(dist_sl, lot);
         break;
   }

   g.risk_usd = risk;
   g.risk_pct = (bal > 0) ? risk / bal * 100.0 : 0;
   g.lot = lot;

   //--- Posiciones
   if(g.block == BLOCK_SL) {
      g.sl = g.buy ? g.en - dist_sl : g.en + dist_sl;
      g.sl_ovr = 0;
   } else if(g.sl_ovr > 0) {
      g.sl = g.sl_ovr;
   } else {
      g.sl = g.buy ? g.en - dist_sl : g.en + dist_sl;
   }
   g.sl_pip = PipsOf(dist_sl);

   double tp_dist;
   if(g.tp_ovr > 0) {
      g.tp = g.tp_ovr;
      tp_dist = MathAbs(g.en - g.tp_ovr);
   } else {
      tp_dist = PipsPrice(g.r * g.sl_pip);
      g.tp = g.buy ? g.en + tp_dist : g.en - tp_dist;
   }
   if(dist_sl > 0) g.r = tp_dist / dist_sl;
   g.tp_pip = PipsOf(tp_dist);
   g.reward = UsdForSlot(tp_dist, g.lot);
   g.tp_pct = (bal > 0) ? g.reward / bal * 100.0 : 0;

   //--- Advertencias
   double mn = SymbolInfoDouble(g_sym, SYMBOL_VOLUME_MIN);
   double mx = SymbolInfoDouble(g_sym, SYMBOL_VOLUME_MAX);
   g.warn = "";
   if(g.lot <= 0)
      g.warn = "Lote 0: ajusta riesgo/distancia/lote";
   else if(g.lot < mn || g.lot > mx)
      g.warn = StringFormat("Lote %.2f fuera [%.2f..%.2f]", g.lot, mn, mx);
   if(g.tp_pip < g.sl_pip)
      g.warn = (g.warn == "" ? "" : g.warn + "  |  ") + "TP < SL en pips";
}

void Draw()
{
   if(!g.power) return;
   if(ObjectFind(g_chart, O_EN) < 0) CreateLines();

   HLine(O_EN, g.en, C_ENTRY, STYLE_DOT, 1, "Entry (arrastrar en Fix)");
   HLine(O_SL, g.sl, C_SL, STYLE_DASH, 2, "Stop Loss");
   HLine(O_TP, g.tp, C_TP, STYLE_DASH, 2, "Take Profit");

   int cw = (int)ChartGetInteger(g_chart, CHART_WIDTH_IN_PIXELS);
   string en_txt = StringFormat("EN %s %s", DoubleToString(g.en, g_digits), g.buy ? "B" : "S");
   Lbl(O_TE, en_txt, cw - 170, PriceToY(g.en) - 4, C_ENTRY, 8);
   if(g.sl > 0) {
      string sl_txt = StringFormat("%.1fp|$%.2f|%.2f%%", g.sl_pip, g.risk_usd, g.risk_pct);
      Lbl(O_TSL, sl_txt, cw - 130, PriceToY(g.sl) - 4, C_SL, 8);
   }
   if(g.tp > 0) {
      string tp_txt = StringFormat("%.1fp|$%.2f|%.1fR", g.tp_pip, g.reward, g.r);
      Lbl(O_TTP, tp_txt, cw - 130, PriceToY(g.tp) - 4, C_TP, 8);
   }
   ChartRedraw(g_chart);
}

void TickUpdate()
{
   double bid = SymbolInfoDouble(g_sym, SYMBOL_BID);
   double ask = SymbolInfoDouble(g_sym, SYMBOL_ASK);
   if(bid <= 0 || ask <= 0) return;

   bool bid_changed = (bid != g.last_bid);
   g.last_bid = bid;

   if(g.live) g.en = g.buy ? ask : bid;

   Calc();
   bool need = g.dirty || (g.live && bid_changed);
   if(!need) return;
   g.dirty = false;

   Draw();
   if(!g.collapse) {
      if(g.sync) {
         g.sync = false;
         RefreshEdits();
         RefreshButtons();
      }
      RefreshInfo();
   }
}

void RefreshEdits()
{
   ObjectSetString(g_chart, E_SLCT, OBJPROP_TEXT, DoubleToString(g.risk_pct, 1));
   ObjectSetString(g_chart, E_SLUS, OBJPROP_TEXT, DoubleToString(g.risk_usd, 0));
   ObjectSetString(g_chart, E_SLPP, OBJPROP_TEXT, DoubleToString(g.sl_pip, 1));
   ObjectSetString(g_chart, E_TPCT, OBJPROP_TEXT, DoubleToString(g.tp_pct, 1));
   ObjectSetString(g_chart, E_TPUS, OBJPROP_TEXT, DoubleToString(g.reward, 0));
   ObjectSetString(g_chart, E_TPPP, OBJPROP_TEXT, DoubleToString(g.tp_pip, 1));
   ObjectSetString(g_chart, E_LOT, OBJPROP_TEXT, DoubleToString(g.lot, 2));
}

void RefreshButtons()
{
   Btn(O_ACT, "Act", C00, R0, 36, BH, g.power ? C_ON : C_OFF);
   Btn(O_BA, "A", C00 + 40, R0, 24, BH, g.block == BLOCK_LOT ? C_ON : C_OFF);
   Btn(O_BB, "B", C00 + 68, R0, 24, BH, g.block == BLOCK_SL ? C_ON : C_OFF);
   Btn(O_BC, "C", C00 + 96, R0, 24, BH, g.block == BLOCK_RISK ? C_ON : C_OFF);
   Btn(O_LIV, "Live", C00, R1, 38, BH, g.live ? C_ON : C_OFF);
   Btn(O_FIX, "Fix", C00 + 42, R1, 38, BH, g.live ? C_OFF : C_ON);
   Btn(O_BUY, "Buy", C00 + 88, R1, 40, BH, g.buy ? C_ON : C_OFF);
   Btn(O_SEL, "Sell", C01 + 88, R1, 40, BH, g.buy ? C_OFF : C_ON);
}

void RefreshInfo()
{
   Lbl(I1, StringFormat("Lote %.2f  |  R %.1f", g.lot, g.r), C00, R5 + 1, g.lot > 0 ? C_ON : C_WARN, 8);
   Lbl(I2, StringFormat("SL %.1fp  |  $%.2f  |  %.2f%%", g.sl_pip, g.risk_usd, g.risk_pct), C00, R6 + 1, C_WH, 8);
   if(g.warn != "")
      Lbl(I3, g.warn, C00, R7 + 1, C_WARN, 8);
   else
      Lbl(I3, StringFormat("TP %.1fp  |  $%.2f  |  %.2f%%", g.tp_pip, g.reward, g.tp_pct), C00, R7 + 1, C_TP, 8);
   Lbl(O_RV, DoubleToString(g.r, 1), C01 + 100, R4 + 3, C_ON);
}

//==================================================
//| Persistencia                                  |
//==================================================
void SaveSettings()
{
   int handle = FileOpen(SETTINGS_FILE, FILE_TXT | FILE_CSV | FILE_WRITE, ",");
   if(handle == INVALID_HANDLE) return;
   FileWrite(handle, (int)g.power, (int)g.live, (int)g.buy, (int)g.collapse, g.block, g.risk_src,
             g.risk_pct, g.lot, g.sl_pip, g.r, g.tp_pip);
   FileClose(handle);
}

void LoadSettings()
{
   int handle = FileOpen(SETTINGS_FILE, FILE_TXT | FILE_CSV | FILE_READ, ",");
   if(handle == INVALID_HANDLE) return;
   g.power    = (int)FileReadNumber(handle) != 0;
   g.live     = (int)FileReadNumber(handle) != 0;
   g.buy      = (int)FileReadNumber(handle) != 0;
   g.collapse = (int)FileReadNumber(handle) != 0;
   g.block    = (int)FileReadNumber(handle);
   g.risk_src = (int)FileReadNumber(handle);
   g.risk_pct = FileReadNumber(handle);
   g.lot      = FileReadNumber(handle);
   g.sl_pip   = FileReadNumber(handle);
   g.r        = FileReadNumber(handle);
   g.tp_pip   = FileReadNumber(handle);
   FileClose(handle);
   if(g.sl_pip < g.min_pips) g.sl_pip = g.min_pips;
   if(g.risk_pct <= 0) g.risk_pct = InpRiskPct;
   if(g.r <= 0) g.r = InpTpMult;
}

//==================================================
//| Eventos                                       |
//==================================================
bool HandleButton(string obj)
{
   if(obj == O_ACT) {
      g.power = !g.power;
      if(!g.power) DelLines();
      else {
         if(g.en <= 0) g.en = g.buy ? SymbolInfoDouble(g_sym, SYMBOL_ASK) : SymbolInfoDouble(g_sym, SYMBOL_BID);
         CreateLines();
      }
      g.sync = true;
      return true;
   }
   if(obj == O_BA) { g.block = BLOCK_LOT; g.sync = true; return true; }
   if(obj == O_BB) { g.block = BLOCK_SL; g.sl_ovr = 0; g.sync = true; return true; }
   if(obj == O_BC) { g.block = BLOCK_RISK; g.sync = true; return true; }
   if(obj == O_LIV) { g.live = true; g.sync = true; return true; }
   if(obj == O_FIX) { g.live = false; g.sync = true; return true; }
   if(obj == O_BUY && !g.buy) {
      g.buy = true;
      double d;
      if(g.sl_ovr > 0) { d = MathAbs(g.en - g.sl_ovr); g.sl_ovr = g.en - d; }
      if(g.tp_ovr > 0) { d = MathAbs(g.en - g.tp_ovr); g.tp_ovr = g.en + d; }
      g.sync = true;
      return true;
   }
   if(obj == O_SEL && g.buy) {
      g.buy = false;
      double d;
      if(g.sl_ovr > 0) { d = MathAbs(g.en - g.sl_ovr); g.sl_ovr = g.en + d; }
      if(g.tp_ovr > 0) { d = MathAbs(g.en - g.tp_ovr); g.tp_ovr = g.en - d; }
      g.sync = true;
      return true;
   }
   if(obj == O_CL) {
      g.collapse = !g.collapse;
      SetCollapse();
      return true;
   }
   return false;
}

void HandleDrag(string obj)
{
   if(!g.power) return;
   if(obj == O_EN) {
      if(g.live) return;
      double new_en = ObjectGetDouble(g_chart, O_EN, OBJPROP_PRICE, 0);
      if(new_en <= 0) return;
      double delta = new_en - g.en;
      if(g.sl_ovr > 0) g.sl_ovr += delta;
      if(g.tp_ovr > 0) g.tp_ovr += delta;
      g.en = new_en;
      g.sync = true;
      g.dirty = true;
   } else if(obj == O_SL) {
      double p = ObjectGetDouble(g_chart, O_SL, OBJPROP_PRICE, 0);
      if(p <= 0) return;
      if(g.buy && p >= g.en) g.buy = false;
      if(!g.buy && p <= g.en) g.buy = true;
      if(g.block == BLOCK_SL) g.block = BLOCK_RISK;
      g.sl_ovr = p;
      if(!g.buy && g.tp_ovr > 0) { double d = MathAbs(g.en - g.tp_ovr); g.tp_ovr = g.en - d; }
      if(g.buy && g.tp_ovr > 0) { double d = MathAbs(g.en - g.tp_ovr); g.tp_ovr = g.en + d; }
      g.sync = true;
      g.dirty = true;
   } else if(obj == O_TP) {
      double p = ObjectGetDouble(g_chart, O_TP, OBJPROP_PRICE, 0);
      if(p <= 0) return;
      if(g.buy && p <= g.en) g.buy = false;
      if(!g.buy && p >= g.en) g.buy = true;
      g.tp_ovr = p;
      g.sync = true;
      g.dirty = true;
   }
}

void HandleEdit(string obj)
{
   double val = StringToDouble(ObjectGetString(g_chart, obj, OBJPROP_TEXT));
   if(val <= 0) { g.sync = true; g.dirty = true; return; }
   double bal = AccountInfoDouble(ACCOUNT_BALANCE);

   if(obj == E_SLCT) {
      g.risk_pct = val;
      g.risk_src = 0;
      if(g.block == BLOCK_RISK) g.block = BLOCK_LOT;
   } else if(obj == E_SLUS) {
      g.risk_usd = val;
      g.risk_src = 1;
      if(g.block == BLOCK_RISK) g.block = BLOCK_LOT;
   } else if(obj == E_SLPP) {
      g.sl_ovr = 0;
      if(val < g.min_pips) val = g.min_pips;
      g.sl_pip = val;
      if(g.block == BLOCK_SL) g.block = BLOCK_LOT;
   } else if(obj == E_TPCT) {
      double reward = bal * val / 100.0;
      if(g.risk_usd > 0) g.r = reward / g.risk_usd;
      g.tp_ovr = 0;
   } else if(obj == E_TPUS) {
      if(g.risk_usd > 0) g.r = val / g.risk_usd;
      g.tp_ovr = 0;
   } else if(obj == E_TPPP) {
      if(g.sl_pip > 0) g.r = val / g.sl_pip;
      g.tp_ovr = 0;
   } else if(obj == E_LOT) {
      g.lot = StepL(val);
      if(g.block == BLOCK_LOT) g.block = BLOCK_RISK;
   }
   g.sync = true;
   g.dirty = true;
}

void ResetForSymbol()
{
   DelAll();
   g_sym    = _Symbol;
   g_point  = SymbolInfoDouble(g_sym, SYMBOL_POINT);
   g_digits = (int)SymbolInfoInteger(g_sym, SYMBOL_DIGITS);
   g.en = 0;
   g.sl = 0;
   g.tp = 0;
   g.sl_ovr = 0;
   g.tp_ovr = 0;
   CreatePanel();
   SetCollapse();
   if(g.power) CreateLines();
   g.dirty = true;
}

//==================================================
//| Ciclo de vida                                 |
//==================================================
int OnInit()
{
   g_chart  = ChartID();
   g_sym    = _Symbol;
   g_point  = SymbolInfoDouble(g_sym, SYMBOL_POINT);
   g_digits = (int)SymbolInfoInteger(g_sym, SYMBOL_DIGITS);

   g.power    = true;
   g.live     = true;
   g.buy      = true;
   g.collapse = false;
   g.block    = BLOCK_LOT;
   g.risk_src = 0;
   g.risk_pct = InpRiskPct;
   g.risk_usd = 0;
   g.sl_pip   = InpSlPips;
   g.sl_ovr   = 0;
   g.tp_pip   = 0;
   g.r        = InpTpMult;
   g.tp_ovr   = 0;
   g.lot      = 0;
   g.min_pips = InpSlMinPips;
   g.en       = 0;
   g.sl       = 0;
   g.tp       = 0;
   g.sl_dist  = 0;
   g.reward   = 0;
   g.tp_pct   = 0;
   g.warn     = "";
   g.sync     = true;
   g.dirty    = true;
   g.last_bid = 0;

   DelAll();
   CreatePanel();
   LoadSettings();
   SetCollapse();

   if(g.power) CreateLines();
   g.sync = true;
   g.dirty = true;
   TickUpdate();
   ChartRedraw(g_chart);
   return INIT_SUCCEEDED;
}

void OnDeinit(const int reason)
{
   SaveSettings();
   DelAll();
}

int OnCalculate(const int rates_total, const int prev_calculated,
                const datetime &time[], const double &open[],
                const double &high[], const double &low[],
                const double &close[], const long &tick_volume[],
                const long &volume[], const int &spread[])
{
   if(g_sym != _Symbol) ResetForSymbol();
   TickUpdate();
   return rates_total;
}

void OnChartEvent(const int id, const long &lparam, const double &dparam, const string &sparam)
{
   if(id == CHARTEVENT_OBJECT_CLICK) {
      if(HandleButton(sparam)) {
         g.dirty = true;
         g.sync = true;
         TickUpdate();
      }
      else if(!g.collapse) {
         RefreshInfo();
      }
      return;
   }
   if(id == CHARTEVENT_OBJECT_DRAG) {
      HandleDrag(sparam);
      TickUpdate();
      return;
   }
   if(id == CHARTEVENT_OBJECT_ENDEDIT) {
      HandleEdit(sparam);
      TickUpdate();
      return;
   }
   if(id == CHARTEVENT_CHART_CHANGE) {
      if(g_sym != _Symbol) { ResetForSymbol(); g.sync = true; TickUpdate(); }
      else if(!g.collapse) { RefreshInfo(); }
      return;
   }
}