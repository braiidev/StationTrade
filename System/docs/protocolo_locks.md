# Protocolo de Locks — Concurrencia

## Por qué existe
Varios agentes (o vos en distintas pestañas) pueden querer trabajar
sobre la misma estrategia al mismo tiempo. Sin esto, uno puede
escribir mientras otro lee a mitad de cambio (dato corrupto o
auditoría "contaminada").

## Alcance del lock
Por **carpeta completa** de estrategia (no archivo individual):
ej. bloquear toda `estrategias/ruptura-rango-01/`.

## Las 4 reglas
1. Antes de ESCRIBIR en una carpeta de estrategias/ o auditorias/,
   el agente chequea si existe su lock en locks/.
2. Si NO existe → lo crea (ver lock_template.yaml), trabaja, lo
   borra al terminar.
3. Si existe y no venció el ttl_minutos → el agente NO escribe.
   Avisa al usuario: "X está trabajando sobre esto, ¿esperamos o
   interrumpimos?"
4. Si existe pero venció el ttl → se considera abandonado (crash,
   pestaña cerrada). Cualquiera puede tomarlo, avisando al usuario.

## Convención de nombre de archivo
El recurso bloqueado usa "__" en vez de "/":
locks/estrategias__ruptura-rango-01.lock.yaml

## Quién decide en caso de conflicto
Siempre el usuario — ningún agente resuelve un conflicto de lock
por su cuenta.
