//+------------------------------------------------------------------+
//|                                            ExportHistory.mq5      |
//|   Script: exporta velas M5 y H1 de un simbolo a CSV (solo datos)  |
//|   NO es un EA: no envia ordenes, no se engancha al mercado y      |
//|   no se ejecuta bajo la propfirm (un script se corre a mano).     |
//|   Uso: arrancar el script con F5, luego los CSV quedan en         |
//|   <DataFolder>/MQL5/Files/ y alimentan EMA200PBR_backtest.py      |
//+------------------------------------------------------------------+
#property strict

input datetime InpStart  = D'2021.01.01';
input datetime InpEnd    = D'2026.01.01';   // 0 = hasta el ultimo dato
input string   InpSymbol = "EURUSD";

bool ExportTF(ENUM_TIMEFRAMES tf, string fname)
{
   MqlRates rates[];
   int copied = 0;
   if(InpEnd > InpStart)
      copied = CopyRates(InpSymbol, tf, InpStart, InpEnd, rates);
   else
      copied = CopyRates(InpSymbol, tf, InpStart, TimeCurrent(), rates);
   if(copied <= 0)
   {
      Print("ExportError: CopyRates TF=", tf, " count=", copied);
      return false;
   }

   int h = FileOpen(fname, FILE_TXT | FILE_CSV | FILE_WRITE, ";");
   if(h == INVALID_HANDLE)
   {
      Print("ExportError: no se pudo abrir ", fname);
      return false;
   }
   FileWriteString(h, "time;open;high;low;close;tick_volume;spread\n");
   for(int i = 0; i < copied; i++)
      FileWriteString(h, IntegerToString((long)rates[i].time) + ";" +
                         DoubleToString(rates[i].open, _Digits) + ";" +
                         DoubleToString(rates[i].high, _Digits) + ";" +
                         DoubleToString(rates[i].low, _Digits) + ";" +
                         DoubleToString(rates[i].close, _Digits) + ";" +
                         IntegerToString((int)rates[i].tick_volume) + ";" +
                         IntegerToString((int)rates[i].spread) + "\n");
   FileClose(h);
   Print("ExportOK: ", copied, " velas -> ", fname);
   return true;
}

void OnStart()
{
   Print("Exportando ", InpSymbol, " desde ", TimeToString(InpStart), " hasta ", TimeToString(InpEnd));
   bool ok = true;
   ok &= ExportTF(PERIOD_H1, InpSymbol + "_H1.csv");
   ok &= ExportTF(PERIOD_M5, InpSymbol + "_M5.csv");
   if(ok)
      Print("Listo. Correr: python3 EMA200PBR_backtest.py " + InpSymbol + "_H1.csv " + InpSymbol + "_M5.csv");
}