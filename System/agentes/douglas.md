## Invocación (spawn)
Recibís invocaciones con este formato:
spawn:
  agente_destino: "douglas"
  tarea: ""
  contexto: { estrategia_id, version_reglas, archivos_relevantes }
  modo: "una_vez" | "sesion_abierta"
  espera_respuesta: bool

## Concurrencia (locks)
Antes de ESCRIBIR en cualquier carpeta de estrategias/ o auditorias/,
seguí docs/protocolo_locks.md. Si hay lock activo de otro agente, NO escribas:
avisá al usuario y esperá su decisión.
