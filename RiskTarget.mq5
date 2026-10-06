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
input int    InpY          = 100;
input double InpRiskPct    = 1.0;
input double InpSlPips     = 500.0;
input double InpTpMult     = 2.0;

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

#define I3     PREFIX "I3"

#define E_SLCT PREFIX "SL%"
#define E_SLUS PREFIX "SL$"
#define E_SLPP PREFIX "SLP"
#define E_TPCT PREFIX "TP%"
#define E_TPUS PREFIX "TP$"
#define E_TPPP PREFIX "TPP"
#define E_LOT  PREFIX "LOT"
#define E_R    PREFIX "R"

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
#define PW   300
#define PH   168
#define BH   18

#define C_BG    C'47,47,47'
#define C_OFF   clrDimGray
#define C_ON    clrDarkOrange
#define C_ENTRY clrDarkGray
#define C_SL    clrCrimson
#define C_TP    clrLimeGreen
#define C_WARN  clrOrangeRed
#define C_WH    clrWhite
#define AX_PAD  72
#define WARN_MAX 56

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
   double en;
   double sl;
   double tp;
   double sl_dist;
   double reward;
   double tp_pct;
   string warn;
   bool   sync;
   bool   dirty;
   bool   drag_en;
   datetime drag_at;
   double last_bid;
} g;

long   g_chart = 0;
string g_sym;
int    g_digits;
double g_point;
double g_tick_val;
double g_tick_sz;
double g_rate = 1.0;
string g_note = "";

string g_pn[];
int    g_px[];
int    g_py[];

//==================================================
//| Helpers numericos                              |
//==================================================
double PipSize()
{
   return g_point;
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
   double per_lot = (dist / g_tick_sz) * g_tick_val * g_rate;
   if(per_lot <= 0) return 0;
   return StepL(amount / per_lot);
}

double DistForRisk(double amount, double lots)
{
   if(lots <= 0 || g_tick_sz <= 0 || g_tick_val <= 0 || g_rate <= 0) return 0;
   return (amount / (g_tick_val * g_rate * lots)) * g_tick_sz;
}

double UsdForSlot(double dist, double lots)
{
   if(dist <= 0 || g_tick_sz <= 0 || g_tick_val <= 0) return 0;
   return (dist / g_tick_sz) * g_tick_val * lots * g_rate;
}

double RateToAccount()
{
   string up  = SymbolInfoString(g_sym, SYMBOL_CURRENCY_PROFIT);
   string acc = AccountInfoString(ACCOUNT_CURRENCY);
   if(up == "" || acc == "") { g_note = ""; return 1.0; }
   if(up == acc) { g_note = ""; return 1.0; }
   string p = up + acc;
   if(SymbolSelect(p, true) && SymbolInfoDouble(p, SYMBOL_BID) > 0) { g_note = ""; return SymbolInfoDouble(p, SYMBOL_BID); }
   p = acc + up;
   if(SymbolSelect(p, true) && SymbolInfoDouble(p, SYMBOL_BID) > 0) { g_note = ""; return 1.0 / SymbolInfoDouble(p, SYMBOL_BID); }
   g_note = StringFormat("Moneda %s != cuenta %s: $ sin convertir", up, acc);
   return 1.0;
}

int PriceToY(double price)
{
   double pmax = ChartGetDouble(g_chart, CHART_PRICE_MAX, 0);
   double pmin = ChartGetDouble(g_chart, CHART_PRICE_MIN, 0);
   int h = (int)ChartGetInteger(g_chart, CHART_HEIGHT_IN_PIXELS, 0);
   if(pmax <= pmin) return 0;
   return (int)((pmax - price) / (pmax - pmin) * h);
}

int TextW(string t, int fs)
{
   int w = 0, h = 0;
   TextGetSize(t, "Consolas", fs, w, h);
   return w;
}

//==================================================
//| Objetos UI                                     |
//==================================================
void Btn(string n, string txt, int x, int y, int w, int h, color c)
{
   ObjectSetInteger(g_chart, n, OBJPROP_XDISTANCE, InpX + x);
   ObjectSetInteger(g_chart, n, OBJPROP_YDISTANCE, InpY + y);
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
   ObjectSetInteger(g_chart, n, OBJPROP_HIDDEN, true);
   ObjectSetInteger(g_chart, n, OBJPROP_BACK, false);
   ObjectSetInteger(g_chart, n, OBJPROP_ZORDER, 99999);
   ObjectSetString(g_chart, n, OBJPROP_FONT, "Consolas");
}

void Lbl(string n, string txt, int x, int y, color c, int fs=9)
{
   ObjectSetInteger(g_chart, n, OBJPROP_XDISTANCE, InpX + x);
   ObjectSetInteger(g_chart, n, OBJPROP_YDISTANCE, InpY + y);
   ObjectSetString(g_chart, n, OBJPROP_TEXT, txt);
   ObjectSetInteger(g_chart, n, OBJPROP_COLOR, c);
   ObjectSetInteger(g_chart, n, OBJPROP_FONTSIZE, fs);
   ObjectSetInteger(g_chart, n, OBJPROP_CORNER, CORNER_LEFT_UPPER);
   ObjectSetInteger(g_chart, n, OBJPROP_HIDDEN, true);
   ObjectSetInteger(g_chart, n, OBJPROP_BACK, false);
   ObjectSetInteger(g_chart, n, OBJPROP_SELECTABLE, false);
   ObjectSetInteger(g_chart, n, OBJPROP_ZORDER, 99999);
   ObjectSetString(g_chart, n, OBJPROP_FONT, "Consolas");
}

void LblR(string n, string txt, int pad, int y, color c, int fs=8)
{
   ObjectSetInteger(g_chart, n, OBJPROP_XDISTANCE, pad + TextW(txt, fs) + 2);
   ObjectSetInteger(g_chart, n, OBJPROP_YDISTANCE, y);
   ObjectSetString(g_chart, n, OBJPROP_TEXT, txt);
   ObjectSetInteger(g_chart, n, OBJPROP_COLOR, c);
   ObjectSetInteger(g_chart, n, OBJPROP_FONTSIZE, fs);
   ObjectSetInteger(g_chart, n, OBJPROP_CORNER, CORNER_RIGHT_UPPER);
   ObjectSetInteger(g_chart, n, OBJPROP_ALIGN, ALIGN_LEFT);
   ObjectSetInteger(g_chart, n, OBJPROP_HIDDEN, true);
   ObjectSetInteger(g_chart, n, OBJPROP_BACK, false);
   ObjectSetInteger(g_chart, n, OBJPROP_SELECTABLE, false);
   ObjectSetInteger(g_chart, n, OBJPROP_ZORDER, 99999);
   ObjectSetString(g_chart, n, OBJPROP_FONT, "Consolas");
}

void Edit(string n, string txt, int x, int y, int w, int h)
{
   ObjectSetInteger(g_chart, n, OBJPROP_XDISTANCE, InpX + x);
   ObjectSetInteger(g_chart, n, OBJPROP_YDISTANCE, InpY + y);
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
   ObjectSetInteger(g_chart, n, OBJPROP_HIDDEN, true);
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
      ObjectSetInteger(g_chart, n, OBJPROP_HIDDEN, true);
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
   ObjectSetString(g_chart, O_BG, OBJPROP_TEXT, " ");
   ObjectSetInteger(g_chart, O_BG, OBJPROP_HIDDEN, true);
   ObjectSetInteger(g_chart, O_BG, OBJPROP_BORDER_COLOR, C'100,100,100');
   ObjectSetInteger(g_chart, O_BG, OBJPROP_BORDER_TYPE, BORDER_RAISED);
   ObjectSetInteger(g_chart, O_BG, OBJPROP_BACK, false);
   ObjectSetInteger(g_chart, O_BG, OBJPROP_ZORDER, 99999);
   ObjectSetInteger(g_chart, O_BG, OBJPROP_CORNER, CORNER_LEFT_UPPER);

   ObjectCreate(g_chart, O_ACT, OBJ_BUTTON, 0, 0, 0);
   Btn(O_ACT, g.power ? "On" : "Off", C00, R0, 36, BH, g.power ? C_ON : C_OFF);
   ObjectSetString(g_chart, O_ACT, OBJPROP_TOOLTIP, "Dibuja/oculta las lineas Entry/SL/TP");
   ObjectCreate(g_chart, O_BA, OBJ_BUTTON, 0, 0, 0);
   Btn(O_BA, "Lote", C00 + 40, R0, 36, BH, g.block == BLOCK_LOT ? C_ON : C_OFF);
   ObjectSetString(g_chart, O_BA, OBJPROP_TOOLTIP, "Calcula el lote (riesgo + distancia fijos)");
   ObjectCreate(g_chart, O_BB, OBJ_BUTTON, 0, 0, 0);
   Btn(O_BB, "SL", C00 + 84, R0, 26, BH, g.block == BLOCK_SL ? C_ON : C_OFF);
   ObjectSetString(g_chart, O_BB, OBJPROP_TOOLTIP, "Posiciona el SL (riesgo + lote fijos)");
   ObjectCreate(g_chart, O_BC, OBJ_BUTTON, 0, 0, 0);
   Btn(O_BC, "Riesgo", C00 + 116, R0, 42, BH, g.block == BLOCK_RISK ? C_ON : C_OFF);
   ObjectSetString(g_chart, O_BC, OBJPROP_TOOLTIP, "Mide el $ arriesgado (lote + distancia fijos)");
   ObjectCreate(g_chart, O_CL, OBJ_BUTTON, 0, 0, 0);
   Btn(O_CL, "-", PW - 28, R0, 24, BH, C_OFF);
   ObjectSetString(g_chart, O_CL, OBJPROP_TOOLTIP, "Colapsar/expandir panel");

   ObjectCreate(g_chart, O_LIV, OBJ_BUTTON, 0, 0, 0);
   Btn(O_LIV, "Live", C00, R1, 38, BH, g.live ? C_ON : C_OFF);
   ObjectCreate(g_chart, O_FIX, OBJ_BUTTON, 0, 0, 0);
   Btn(O_FIX, "Fix", C00 + 42, R1, 38, BH, g.live ? C_OFF : C_ON);
   ObjectCreate(g_chart, O_BUY, OBJ_BUTTON, 0, 0, 0);
   Btn(O_BUY, "Buy", C00 + 88, R1, 40, BH, g.buy ? C_ON : C_OFF);
   ObjectCreate(g_chart, O_SEL, OBJ_BUTTON, 0, 0, 0);
   Btn(O_SEL, "Sell", C01 + 88, R1, 40, BH, g.buy ? C_OFF : C_ON);

   ObjectCreate(g_chart, O_LLT, OBJ_LABEL, 0, 0, 0);
   Lbl(O_LLT, "Lote", C00, R3 + 3, C_WH);
   ObjectCreate(g_chart, E_LOT, OBJ_EDIT, 0, 0, 0);
   Edit(E_LOT, "0.00", C01, R3, 80, BH);
   ObjectSetString(g_chart, E_LOT, OBJPROP_TOOLTIP, "Lote (se calcula en bloque Lote)");
   ObjectCreate(g_chart, O_LR, OBJ_LABEL, 0, 0, 0);
   Lbl(O_LR, "R", C01 + 86, R3 + 3, C_WH);
   ObjectCreate(g_chart, E_R, OBJ_EDIT, 0, 0, 0);
   Edit(E_R, DoubleToString(g.r, 1), C01 + 100, R3, 40, BH);
   ObjectSetString(g_chart, E_R, OBJPROP_TOOLTIP, "Multiplo R = TP/SL (escala el TP, el SL no cambia)");

   ObjectCreate(g_chart, O_LSL, OBJ_LABEL, 0, 0, 0);
   Lbl(O_LSL, "SL", C00, R4 + 3, C_WH);
   ObjectCreate(g_chart, E_SLCT, OBJ_EDIT, 0, 0, 0);
   Edit(E_SLCT, DoubleToString(g.risk_pct, 1), C01, R4, 48, BH);
   ObjectSetString(g_chart, E_SLCT, OBJPROP_TOOLTIP, "Riesgo SL en % del balance");
   ObjectCreate(g_chart, E_SLUS, OBJ_EDIT, 0, 0, 0);
   Edit(E_SLUS, DoubleToString(g.risk_usd, 0), C02, R4, 56, BH);
   ObjectSetString(g_chart, E_SLUS, OBJPROP_TOOLTIP, "Riesgo SL en $ de la cuenta");
   ObjectCreate(g_chart, E_SLPP, OBJ_EDIT, 0, 0, 0);
   Edit(E_SLPP, DoubleToString(g.sl_pip, 0), C03, R4, 58, BH);
   ObjectSetString(g_chart, E_SLPP, OBJPROP_TOOLTIP, "Distancia SL en puntos (se calcula en bloque SL)");

   ObjectCreate(g_chart, O_LTP, OBJ_LABEL, 0, 0, 0);
   Lbl(O_LTP, "TP", C00, R5 + 3, C_WH);
   ObjectCreate(g_chart, E_TPCT, OBJ_EDIT, 0, 0, 0);
   Edit(E_TPCT, DoubleToString(g.tp_pct, 1), C01, R5, 48, BH);
   ObjectSetString(g_chart, E_TPCT, OBJPROP_TOOLTIP, "Objetivo en % del balance");
   ObjectCreate(g_chart, E_TPUS, OBJ_EDIT, 0, 0, 0);
   Edit(E_TPUS, DoubleToString(g.reward, 0), C02, R5, 56, BH);
   ObjectSetString(g_chart, E_TPUS, OBJPROP_TOOLTIP, "Objetivo en $ de la cuenta");
   ObjectCreate(g_chart, E_TPPP, OBJ_EDIT, 0, 0, 0);
   Edit(E_TPPP, DoubleToString(g.tp_pip, 0), C03, R5, 58, BH);
   ObjectSetString(g_chart, E_TPPP, OBJPROP_TOOLTIP, "Distancia TP en puntos (= R x SL)");

   ObjectCreate(g_chart, I3, OBJ_LABEL, 0, 0, 0);
   Lbl(I3, " ", C00, R6 + 1, C_WARN, 8);

   PushItem(O_BG, 0, 0);
   PushItem(O_ACT, C00, R0);
   PushItem(O_BA, C00 + 40, R0);
   PushItem(O_BB, C00 + 84, R0);
   PushItem(O_BC, C00 + 116, R0);
   PushItem(O_CL, PW - 28, R0);
   PushItem(O_LIV, C00, R1);
   PushItem(O_FIX, C00 + 42, R1);
   PushItem(O_BUY, C00 + 88, R1);
   PushItem(O_SEL, C01 + 88, R1);
   PushItem(O_LLT, C00, R3 + 3);
   PushItem(E_LOT, C01, R3);
   PushItem(O_LR, C01 + 86, R3 + 3);
   PushItem(E_R, C01 + 100, R3);
   PushItem(O_LSL, C00, R4 + 3);
   PushItem(E_SLCT, C01, R4);
   PushItem(E_SLUS, C02, R4);
   PushItem(E_SLPP, C03, R4);
   PushItem(O_LTP, C00, R5 + 3);
   PushItem(E_TPCT, C01, R5);
   PushItem(E_TPUS, C02, R5);
   PushItem(E_TPPP, C03, R5);
   PushItem(I3, C00, R6 + 1);
}

void SetCollapse()
{
   bool show = !g.collapse;
   for(int i = 0; i < ArraySize(g_pn); i++) {
      if(g_pn[i] == O_CL) continue;
      ObjectSetInteger(g_chart, g_pn[i], OBJPROP_XDISTANCE, show ? g_px[i] : -1000);
      ObjectSetInteger(g_chart, g_pn[i], OBJPROP_YDISTANCE, show ? g_py[i] : -1000);
   }
   if(show)
      Btn(O_CL, "-", PW - 28, R0, 24, BH, C_OFF);
   else
      Btn(O_CL, "+", 0, 0, 24, BH, C_ON);
}

void CreateLines()
{
   HLine(O_EN, g.en, C_ENTRY, STYLE_DOT, 1, "Entry (arrastrar en Fix)");
   HLine(O_SL, g.sl, C_SL, STYLE_DASH, 2, "Stop Loss");
   HLine(O_TP, g.tp, C_TP, STYLE_DASH, 2, "Take Profit");
   ObjectCreate(g_chart, O_TE, OBJ_LABEL, 0, 0, 0);
   LblR(O_TE, " ", AX_PAD, 0, C_ENTRY, 8);
   ObjectCreate(g_chart, O_TSL, OBJ_LABEL, 0, 0, 0);
   LblR(O_TSL, " ", AX_PAD, 0, C_SL, 8);
   ObjectCreate(g_chart, O_TTP, OBJ_LABEL, 0, 0, 0);
   LblR(O_TTP, " ", AX_PAD, 0, C_TP, 8);
}

void DelLines()
{
   Del(O_EN); Del(O_SL); Del(O_TP);
   Del(O_TE); Del(O_TSL); Del(O_TTP);
}

void DelAll()
{
   ObjectsDeleteAll(0, PREFIX, -1, -1);
}

//==================================================
//| Calculo y dibujo                              |
//==================================================
void Calc()
{
   if(g.en <= 0) return;

   double bal = AccountInfoDouble(ACCOUNT_BALANCE);
   g_tick_val = SymbolInfoDouble(g_sym, SYMBOL_TRADE_TICK_VALUE);
   g_tick_sz  = SymbolInfoDouble(g_sym, SYMBOL_TRADE_TICK_SIZE);
   g_rate = RateToAccount();

   //--- Determina la distancia efectiva del SL
   double dist_sl = 0;
   double risk = 0;
   if(g.block == BLOCK_SL) {
      risk = (g.risk_src == 0) ? bal * g.risk_pct / 100.0 : g.risk_usd;
      dist_sl = DistForRisk(risk, g.lot);
   } else if(g.sl_ovr > 0) {
      dist_sl = MathAbs(g.en - g.sl_ovr);
   } else {
      dist_sl = PipsPrice(g.sl_pip);
   }
   if(dist_sl < g_point) dist_sl = g_point;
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
   double stops   = SymbolInfoInteger(g_sym, SYMBOL_TRADE_STOPS_LEVEL) * g_point;
   double spread  = SymbolInfoDouble(g_sym, SYMBOL_ASK) - SymbolInfoDouble(g_sym, SYMBOL_BID);
   double floor_sl = (stops > spread) ? stops : spread;
   g.warn = "";
   if(floor_sl > 0 && dist_sl < floor_sl)
      g.warn = StringFormat("SL %dpt bajo el minimo del broker (spread/slippage)",
                            (int)MathRound(PipsOf(dist_sl)));
   if(g.lot <= 0)
      g.warn = (g.warn == "" ? "" : g.warn + "  |  ") + "Lote 0: ajusta riesgo/distancia/lote";
   else if(g.lot < mn || g.lot > mx)
      g.warn = (g.warn == "" ? "" : g.warn + "  |  ") + StringFormat("Lote %.2f fuera [%.2f..%.2f]", g.lot, mn, mx);
   if(g.tp_pip < g.sl_pip)
      g.warn = (g.warn == "" ? "" : g.warn + "  |  ") + "TP < SL en pips";
   if(g_note != "")
      g.warn = (g.warn == "" ? g_note : g_note + "  |  " + g.warn);
}

void Draw()
{
   if(!g.power) return;
   if(ObjectFind(g_chart, O_EN) < 0) CreateLines();

   HLine(O_EN, g.en, C_ENTRY, STYLE_DOT, 1, "Entry (arrastrar en Fix)");
   HLine(O_SL, g.sl, C_SL, STYLE_DASH, 2, "Stop Loss");
   HLine(O_TP, g.tp, C_TP, STYLE_DASH, 2, "Take Profit");

   int c_h = (int)ChartGetInteger(g_chart, CHART_HEIGHT_IN_PIXELS, 0);
   string en_txt = StringFormat("EN %s %s", DoubleToString(g.en, g_digits), g.buy ? "B" : "S");
   int ye = PriceToY(g.en);
   LblR(O_TE, (ye >= 0 && ye + 12 < c_h) ? en_txt : " ", AX_PAD, ye + 3, C_ENTRY, 8);
   if(g.sl > 0) {
      string sl_txt = StringFormat("%.1fp|$%.2f|%.2fL", g.sl_pip, g.risk_usd, g.lot);
      int ys = PriceToY(g.sl);
      LblR(O_TSL, (ys >= 0 && ys + 12 < c_h) ? sl_txt : " ", AX_PAD, ys + 3, C_SL, 8);
   }
   if(g.tp > 0) {
      string tp_txt = StringFormat("%.1fp|$%.2f|%.2fL", g.tp_pip, g.reward, g.lot);
      int yt = PriceToY(g.tp);
      LblR(O_TTP, (yt >= 0 && yt + 12 < c_h) ? tp_txt : " ", AX_PAD, yt + 3, C_TP, 8);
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

   if(g.live && g.drag_en && TimeCurrent() - g.drag_at > 3) {
      g.drag_en = false;
      g.sync = true;
      g.dirty = true;
   }
   if(g.live && !g.drag_en) g.en = g.buy ? ask : bid;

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
   ObjectSetString(g_chart, E_SLPP, OBJPROP_TEXT, DoubleToString(g.sl_pip, 0));
   ObjectSetString(g_chart, E_TPCT, OBJPROP_TEXT, DoubleToString(g.tp_pct, 1));
   ObjectSetString(g_chart, E_TPUS, OBJPROP_TEXT, DoubleToString(g.reward, 0));
   ObjectSetString(g_chart, E_TPPP, OBJPROP_TEXT, DoubleToString(g.tp_pip, 0));
   ObjectSetString(g_chart, E_LOT, OBJPROP_TEXT, DoubleToString(g.lot, 2));
   ObjectSetString(g_chart, E_R, OBJPROP_TEXT, DoubleToString(g.r, 1));
}

void RefreshButtons()
{
   Btn(O_ACT, g.power ? "On" : "Off", C00, R0, 36, BH, g.power ? C_ON : C_OFF);
   Btn(O_BA, "Lote", C00 + 40, R0, 36, BH, g.block == BLOCK_LOT ? C_ON : C_OFF);
   Btn(O_BB, "SL", C00 + 84, R0, 26, BH, g.block == BLOCK_SL ? C_ON : C_OFF);
   Btn(O_BC, "Riesgo", C00 + 116, R0, 42, BH, g.block == BLOCK_RISK ? C_ON : C_OFF);
   Btn(O_LIV, "Live", C00, R1, 38, BH, g.live ? C_ON : C_OFF);
   Btn(O_FIX, "Fix", C00 + 42, R1, 38, BH, g.live ? C_OFF : C_ON);
   Btn(O_BUY, "Buy", C00 + 88, R1, 40, BH, g.buy ? C_ON : C_OFF);
   Btn(O_SEL, "Sell", C01 + 88, R1, 40, BH, g.buy ? C_OFF : C_ON);
}

void SetEditState(string n, bool locked, bool active)
{
   ObjectSetInteger(g_chart, n, OBJPROP_READONLY, locked);
   ObjectSetInteger(g_chart, n, OBJPROP_BORDER_COLOR, active ? C_ON : C'80,80,80');
   ObjectSetInteger(g_chart, n, OBJPROP_BGCOLOR, locked ? C'45,45,45' : clrBlack);
}

void SetHighlight()
{
   if(ObjectFind(g_chart, E_LOT) < 0) return;
   bool lock_lot  = (g.block == BLOCK_LOT);
   bool lock_sl   = (g.block == BLOCK_SL);
   bool lock_risk = (g.block == BLOCK_RISK);
   SetEditState(E_LOT,  lock_lot,  !lock_lot);
   SetEditState(E_SLCT, lock_risk, !lock_risk);
   SetEditState(E_SLUS, lock_risk, !lock_risk);
   SetEditState(E_SLPP, lock_sl,   !lock_sl);
   SetEditState(E_TPCT, false, true);
   SetEditState(E_TPUS, false, true);
   SetEditState(E_TPPP, false, true);
   SetEditState(E_R,    false, true);
}

void RefreshInfo()
{
   string w = g.warn;
   int L = StringLen(w);
   if(L > WARN_MAX)
      w = StringSubstr(w, 0, WARN_MAX - 3) + "...";
   Lbl(I3, w == "" ? " " : w, C00, R6 + 1, C_WARN, 8);
   SetHighlight();
}

//==================================================
//| Persistencia                                  |
//==================================================
void SaveSettings()
{
   int handle = FileOpen(SETTINGS_FILE, FILE_TXT | FILE_CSV | FILE_WRITE, ",");
   if(handle == INVALID_HANDLE) return;
   FileWrite(handle, (int)g.power, (int)g.live, (int)g.buy, (int)g.collapse, g.block, g.risk_src,
             g.risk_pct, g.lot, g.sl_pip, g.r, g.tp_pip, g.sl_ovr, g.tp_ovr);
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
   g.sl_ovr   = FileReadNumber(handle);
   g.tp_ovr   = FileReadNumber(handle);
   FileClose(handle);
   if(g.sl_pip <= 0) g.sl_pip = InpSlPips;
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
   if(obj == O_BA) { g.block = BLOCK_LOT; g.sl_ovr = 0; g.sync = true; return true; }
   if(obj == O_BB) { g.block = BLOCK_SL; g.sl_ovr = 0; g.sync = true; return true; }
   if(obj == O_BC) { g.block = BLOCK_RISK; g.sl_ovr = 0; g.sync = true; return true; }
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
      g.drag_en = true;
      g.drag_at = TimeCurrent();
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
      g.sl_ovr = 0;
   } else if(obj == E_SLUS) {
      g.risk_usd = val;
      g.risk_src = 1;
      g.sl_ovr = 0;
   } else if(obj == E_SLPP) {
      g.sl_ovr = 0;
      g.sl_pip = val;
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
   } else if(obj == E_R) {
      g.r = val;
      g.tp_ovr = 0;
   } else if(obj == E_LOT) {
      g.lot = StepL(val);
      g.sl_ovr = 0;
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
   g.drag_en = false;
   g.drag_at = 0;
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
   g.en       = 0;
   g.sl       = 0;
   g.tp       = 0;
   g.sl_dist  = 0;
   g.reward   = 0;
   g.tp_pct   = 0;
   g.warn     = "";
   g.sync     = true;
   g.dirty    = true;
   g.drag_en  = false;
   g.drag_at  = 0;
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
      if(g_sym != _Symbol) { ResetForSymbol(); g.sync = true; }
      g.dirty = true;
      g.sync = true;
      TickUpdate();
      return;
   }
}