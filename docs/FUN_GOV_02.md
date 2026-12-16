# FUN-GOV-02 · Revisión independiente de Recaudos Aprobado

15 de diciembre de 2026 · Solo QA sintético. **Recomendación actual — NO APTO para solicitar activación productiva.** Las modalidades verificadas cuadran. Dos consultas superan nueve segundos en el p95 a 10.000 obligaciones. Falta dimensionar la carga objetivo, clasificar la cartera real en lectura autorizada y ensayar la migración adicional sobre una copia representativa desidentificada. Mantener ambos interruptores apagados hasta cerrar estos puntos. Las seis decisiones de producto del apartado final siguen bloqueadas y no impidieron probar el resto.

## Alcance y trazabilidad

- Base cotejada con main remoto `564773690c39658f898ef34325cf1b642eef7aa5`. Inicio limpio en `feature/consolidacion-recaudos-aprobado`, `275e6a8054cb74a4d32f0798b73f2df3bdf7f561`, cuatro commits sobre la base. La comparación con `8eb5ccd3d255bc6a4d4050e0bd7b7586b0f02cf6` añade únicamente `docs/FUN_GOV_01.md`. Se conservaron los 37 worktrees y sus cambios, sin stashes que mover.
- Código corregido `57b9105974f89a1953dc82298e0a85d716fb4295`. El commit de este informe solo añade documentación. Alcance de la revisión desde main, incluidas migraciones, modelos, servicios, permisos, portal, tableros, plantillas, notificaciones y pruebas. Sin incorporar el rediseño premium.
- Staging compartido consultado sin modificar, SHA `2f9810f7bfa17d08363f9211d23988ce2a15fca7`, mismo árbol que main, esquema 0041, salud HTTPS 200. Web, worker, outbox, escáner y captura SMTP activos. Monitor y recordatorios en espera. Una unidad transitoria previa de prueba de alertas figuraba fallida, sin intervención. Recaudos habilitado, maestro desactivado, piloto detenido y sin designación. Correo QA sin entrega real.
- El ensayo se desplegó en una instancia **local de staging** separada con PostgreSQL 16.13, configuración staging, DEBUG desactivado, sin cargar .env ni datos de producción. Almacenamiento privado independiente, estáticos recogidos, correo QA limitado a loopback sin reenvío, sin procesos de entrega, webhooks externos ni tareas programadas. Sin cambios en el VPS, main ni producción.

## Hallazgos y correcciones

| Gravedad | Reproducción | Corrección y prueba |
|---|---|---|
| Crítica | Con 0043, reducir por SQL el monto de un ingreso aplicado a $1 generó disponible negativo. Borrar una aplicación histórica liberó dinero. Se revirtió cada ensayo. | 0044 bloquea UPDATE y DELETE en nueve tablas de historial, incluida la evidencia. Los mismos dos intentos fallaron y se verificaron las huellas. |
| Alta | La barrera por ingreso no impedía introducir por otra conciliación una cuota íntegra tras empezar el libro del mismo contrato. La validación de modelo sola tampoco protege vínculos ni líneas escritas por otras vías. | Bloqueo de contrato, comprobación de origen, fecha, secuencia, capital e interés de la vía íntegra, resolución única de reportes y cuadre diferido de líneas. Pruebas de inserción directa, incluida cabecera sin líneas y línea adicional. |
| Alta | En la fecha de vencimiento, pagar interés más $1 a capital extraordinario sobre $90.101 desplazaba $90.100 al vencimiento siguiente. | Se rechaza la reproyección con DUE_PRINCIPAL_REVIEW_REQUIRED. El operador puede elegir parcial ordinario o completar la cuota. No se cambia el contrato. |
| Media | Dos aplicaciones independientes competían por el mismo control global en modo ordinario. | Lecturas FOR SHARE de control e institución, cambio de reglas exclusivo y bloqueo transaccional del contrato y del ingreso. El piloto conserva la serialización. |
| Media | Cartera repetía los indicadores y consultaba la proyección por cuota. | Agregación PostgreSQL en una instantánea de lectura, filtros y autorización compilados por Django, hidratación de 25 filas. Se conserva el cálculo ORM alternativo. Se requiere mantener las dos vías equivalentes en nuevas reglas. |
| Media | La administración directa excedía el ancho móvil en 51 px y faltaba contexto en las vistas previas. | Controles existentes, etiquetas compactas, detalle de importes y distinción entre regla financiera y ausencia de convenio. Repetición con hojas de estilo verificadas. |

**Controles conservados.** La cuenta receptora y la referencia bancaria normalizada identifican el ingreso. Coincidir en importe no prueba identidad. Si difieren contrato, importe o fecha, hay que revisar antes de reutilizarlo. Un reporte tardío queda asociado como evidencia sin crear otro ingreso. Un reporte del pagador requiere confirmación bancaria. El registro directo exige soporte bancario y admite ausencia de comprobante del pagador. La huella de la vista previa, la clave de idempotencia y el bloqueo del contrato evitan confirmar una simulación obsoleta. La compensación invierte el último asiento admisible, conserva fecha y evidencia y se serializa. Dos compensaciones competidoras dejaron una inversión.

El administrador activo puede configurar directamente sin simular aprobadores. El operador necesita permiso y alcance institucional por acción. Se rechazan el estudiante y el operador fuera de alcance. La regla se resuelve por fecha bancaria. La excepción institucional precede a la general y un vacío histórico no habilita una regla por defecto. Se conservan correos de confirmación y aplicación diferenciados, con verificación de destinatario. Asociación y reintento no crean otro hecho económico. El reparto se calcula con el convenio aplicable, por ingreso y con redondeo a centavos. «Sin política aprobada» en el reparto comercial puede coexistir con una regla financiera activa.

**Límites.** Los disparadores son defensa adicional de PostgreSQL. No sustituyen las comprobaciones de actor, estado del plan, contenido de la evidencia y simulación del servicio. No conceder a los procesos de aplicación DDL, TRUNCATE ni la propiedad de las tablas. El control de UPDATE y DELETE no certifica todo INSERT arbitrario ni evita que un administrador de base desactive disparadores. Revisar previamente operaciones legítimas de limpieza y futuras migraciones que pretendan editar historial.

## Ensayo de actualización y recuperación

1. Se partió de 0041 en una base nueva con contratos sintéticos, aplicación íntegra, ingreso pendiente, convenio de prueba y archivos privados. Se restauró el dump en otra base y se verificó la copia privada leyendo los soportes con el servicio. SHA-256 del dump de ensayo `94d64f94833c0c8ba74c442286cb6f48931b5537313f9e1cd8767b2791534e66`.
2. Maestro y régimen ordinario apagados. 0042_consolidar_recaudos añade asociaciones y versionamiento con restricciones de origen y unicidad. 0043_limite_ingreso instala los topes de inserción y la exclusión por ingreso. 0044_integridad_recaudos añade la protección de historial y las verificaciones anteriores. Su precontrol detiene saldos negativos, sobregiros, importes íntegros incompatibles o mezcla de vías en un ingreso. No repara ni reescribe saldos.
3. Coincidieron las huellas de solicitudes, fotografías contractuales, cuotas, conciliaciones, aplicaciones, reportes, convenios y movimientos. Recibido $136.528,25 = capital $90.101 + interés $11.427 + disponible $35.000,25. Login correcto, salud, tablero, Cartera y Políticas HTTP 200. Django check limpio, makemigrations --check sin cambios y migrate --plan vacío tras 0044.
4. Se configuró por la interfaz una regla general indefinida de interés primero y una excepción de cuota contractual completa con máximo una vencida. Piloto detenido. La operación ordinaria se activó únicamente en procesos del ensayo. Maestro apagado bloqueó la vía histórica, la aplicación y la compensación. Al cerrar se verificaron ambos interruptores apagados y el piloto detenido.

## Verificación funcional

### Caso sintético equivalente a Jowalth

Los ingresos se registraron fuera de orden y se aplicaron por fecha efectiva. Importes en pesos colombianos.

| Fecha bancaria | Ingreso | Interés | Capital | Pendiente cuota 1 |
|---|---:|---:|---:|---:|
| 01/12/2026 | 36.607 | 13.713 | 22.894 | 200.000 |
| 11/12/2026 | 200.000 | 0 | 200.000 | 0 |
| Total | 236.607 | 13.713 | 222.894 | 0 |

Capital pendiente $1.148.359 y saldo programado $1.183.039. Portal tras el primer tramo con $200.000 pendientes. Dos ingresos originales intactos, segunda cuota intacta, cero duplicados y cero excedentes. Se repitieron confirmaciones. En otro contrato, después de aplicar $10.000 de $400.000, el comprobante tardío quedó vinculado una sola vez y siguieron disponibles $390.000. Sin correo externo.

### Otros recorridos

| Operación aislada | Capital | Interés | Disponible del tramo | Capital restante | Cuotas proyectadas o pendientes |
|---|---:|---:|---:|---:|---:|
| Anticipo por $315.000 | 274.734 | 40.266 | 0 | 867.977 | 9 |
| Extraordinario por $400.000 | 400.000 | 0 | 0 | 742.711 | 8 |
| Liquidación con $2.000.000 | 1.142.711 | 0 | 857.289 | 0 | 0 |

Se forzaron las restricciones diferidas antes de revertir los ensayos transitorios. Misma huella inicial y mismo número de avisos tras rollback. El corte sintético persistente cuadró en $5.973.135,25 = $312.995 + $38.140,25 + $5.622.000. El excedente sigue en el ingreso, sin devolución automática. La prueba de transición conserva una aplicación íntegra histórica y compensa solo el asiento nuevo.

**Evidencia visual.** Edge por HTTPS local con sesiones de QA y JavaScript desactivado. 19 vistas a 390 y 1440 px, 38 capturas válidas, 0 px de desborde de página. Administrador real de QA con política de interés primero abierta por teclado, registro, duplicado, cuota completa, anticipo, extraordinario, liquidación, compensación, tablero con y sin convenio. Operador con confirmación bancaria, asociación tardía, parcial, libro, Cartera y detalle. Estudiante con portal, pagos y seguimiento. Las capturas muestran estados y vistas previas. Se cotejaron los efectos mediante servicios y pruebas transaccionales, sin atribuir a un clic lo probado por código. Anchos emulados, sin ensayo físico.

### Pruebas en PostgreSQL

| Tanda | Resultado | Alcance |
|---|---:|---|
| Regresión amplia | 376/376 en 1.007,868 s | 369 pruebas de referencia y las primeras siete regresiones de integridad. Ejecutada antes de terminar las optimizaciones y el bloqueo de vencimiento. |
| Segunda comprobación | 73/73 en 316,486 s | Seguimiento de Cartera, consolidación, gobierno, integridad y navegador del libro tras los cambios de lectura y bloqueo. |
| Cierre de código | 88/88 en 272,163 s | Integridad con las nueve regresiones, libro de pagos, piloto de caso único, tablero y consolidación. Incluye el vencimiento de hoy. |

Las tandas se solapan. No equivalen a una sola ejecución completa del último commit. La comprobación final de staging aislado volvió a forzar restricciones y a verificar las huellas, salud 200, rechazo de la postergación de capital y cierre de interruptores. Las mediciones de carga y las capturas preceden al último bloqueo de vencimiento y no usan ese escenario.

## Mediciones reproducibles de carga

PostgreSQL 16.13 local, JIT encendido, jit_above_cost 100000, shared_buffers 128 MB, fsync activo, aislamiento de sesión READ COMMITTED. Cartera y reparto usan instantánea de lectura consistente. Sin desactivar JIT en despliegue. Los tests de regresión aceleran PBKDF2 y desactivan JIT solo en sus procesos. El equipo también ejecutaba otras bases de QA. Las cifras son observaciones de laboratorio, no capacidad garantizada del VPS.

Para cada tamaño, dos instituciones, 12 cuotas por obligación, N + 1 ingresos y N/2 aplicaciones históricas. Mismo cliente Django autenticado en proceso para tablero, Cartera en Aplicados y detalle. Sin latencia de Internet. Vista previa y confirmación por servicio de parcial de $1, clave nueva y token recalculado antes de cronometrar cada confirmación. Una ejecución de calentamiento y 20 medidas por operación, p95 por rango más próximo superior. Conteo y tiempos de SQL mediante execute_wrapper. Se conserva una muestra de EXPLAIN ANALYZE con buffers de la lectura más costosa de la última iteración, no de escrituras.

| Obligaciones | Operación | ms mediana / p95 / máx. | Consultas mediana / p95 / máx. |
|---:|---|---:|---:|
| 100 | Tablero | 103.94 / 138.97 / 177.25 | 10 / 10 / 10 |
| 100 | Cartera | 323.6 / 501.48 / 563.06 | 7 / 7 / 7 |
| 100 | Detalle | 164.41 / 262.92 / 263.08 | 14 / 14 / 14 |
| 100 | Vista previa | 60.33 / 74.38 / 76.15 | 18 / 18 / 18 |
| 100 | Contabilización | 161.72 / 247.71 / 267.99 | 58 / 58 / 58 |
| 1000 | Tablero | 219.86 / 306.55 / 345.13 | 10 / 10 / 10 |
| 1000 | Cartera | 682.05 / 1246.22 / 1769.21 | 7 / 7 / 7 |
| 1000 | Detalle | 518.23 / 625.71 / 628.17 | 14 / 14 / 14 |
| 1000 | Vista previa | 116.13 / 274.25 / 320.68 | 17 / 17 / 17 |
| 1000 | Contabilización | 273.38 / 442.65 / 713.83 | 58 / 58 / 58 |
| 10000 | Tablero | 4374.6 / 9327.29 / 10057.57 | 10 / 10 / 10 |
| 10000 | Cartera | 5427.97 / 9078.33 / 10208 | 7 / 7 / 7 |
| 10000 | Detalle | 2168.95 / 3002.64 / 3150.7 | 14 / 14 / 14 |
| 10000 | Vista previa | 130.74 / 153.51 / 248.57 | 17 / 17 / 17 |
| 10000 | Contabilización | 225.39 / 320.88 / 348.4 | 58 / 58 / 58 |

No se observó N+1 por fila en estas mediciones. Persiste trabajo proporcional al universo filtrado. Antes del ajuste una lectura de Cartera a 10.000 tomó 71.214,18 ms y 13 consultas. El plan costaba 649.283,15, con 28.395,74 ms de ejecución y 17.714,97 ms de JIT. La materialización y las subconsultas correlacionadas repetían agregaciones hasta 120.000 veces. La comparación previa es una muestra, no un percentil. Con la nueva consulta, coste 10.170,10, ejecución 7.592,26 ms y JIT 0 ms por decisión del optimizador. Se usan los índices existentes de secuencia de libro, fotografía vigente y aplicación única por cuota. No hay evidencia suficiente para agregar un índice por intuición.

En la traza final del tablero la lectura destacada tomó 170,30 ms frente a varios segundos de respuesta completa. Medir el procesamiento del reparto en Python y los costes de materialización antes de cambiar índices. En Cartera revisar la selección de claves, el array de IDs que crece con el conjunto y la proyección sin paginar. El detalle merece revisar el agregado sobre contratos ajenos a la fila. Repetir en capacidad representativa con varias conexiones, planes extraordinarios y un umbral acordado antes de escalar.

### Concurrencia

Cada fila representa 20 pares de obligaciones distintas, dos conexiones sincronizadas por barrera y 40 observaciones **por confirmación**. Las tres columnas numéricas muestran mediana / p95 / máximo en ms. Las sentencias incluyen ejecución, viaje y esperas de todas las lecturas con bloqueo de cada confirmación.

| Obligaciones | Instituciones | Confirmación concurrente, ms | Sentencias con bloqueo, ms | Primer control, ms |
|---:|---|---:|---:|---:|
| 100 | distintas | 331.35 / 604.46 / 692.12 | 80.46 / 284.27 / 441.94 | 1.66 / 4.42 / 10.45 |
| 100 | misma | 288.49 / 449.88 / 576.9 | 76.27 / 204.38 / 284.61 | 1.45 / 11.23 / 14.47 |
| 1000 | distintas | 352.21 / 646.41 / 806.88 | 86.3 / 280.23 / 316.91 | 1.9 / 4.54 / 7.47 |
| 1000 | misma | 266.46 / 442.59 / 530.53 | 69.37 / 217.96 / 257.43 | 1.3 / 2.6 / 3.22 |
| 10000 | distintas | 353.68 / 652.18 / 784.64 | 105.49 / 322.22 / 378.7 | 1.54 / 9.54 / 16.98 |
| 10000 | misma | 342.97 / 488.09 / 859.96 | 92.28 / 239.55 / 388.04 | 1.56 / 4.56 / 6.14 |

Con retención artificial de 200 ms del primer bloqueo, el segundo control llegó a 358,75 ms antes del cambio. Tras él, los dos primeros bloqueos de instituciones distintas tardaron 1,31 y 1,77 ms. La evidencia reutilizada en la carga puede serializar pasos posteriores. Para medir contención real se tomó el control en exclusiva y se confirmó el bloqueo del lector con pg_blocking_pids antes de sostenerlo 100 ms. Veinte esperas desde la constatación hasta recoger el lector dieron 122,66 / 159,81 / 169,23 ms, incluida planificación del proceso. No interpretar el tiempo de una consulta como espera pura del motor.

| Obligaciones | Recibido | Capital | Interés | Disponible |
|---:|---:|---:|---:|---:|
| 100 | 10187800.25 | 4505050.00 | 571451.00 | 5111299.25 |
| 1000 | 101563000.25 | 45050500.00 | 5713702.00 | 50798798.25 |
| 10000 | 1015315000.25 | 450505000.00 | 57135303.00 | 507674697.25 |

Las tres corridas verificaron la igualdad de recibido con capital, interés y disponible usando Decimal. Las carreras sobre el mismo destino se validaron aparte como pruebas de integridad e idempotencia.

## Seis decisiones financieras abiertas

Ejemplos sintéticos en COP. Son propuestas de discusión, sin cambios contractuales ni autorización de movimientos. Mantener trazabilidad por fecha, contrato y regla de origen. Un eventual reparto 80/20 solo ilustra el efecto, sin configurar un convenio real.

| Caso y situación inicial | Opción conservadora | Alternativa que requiere definición | Efecto contractual, portal y reparto |
|---|---|---|---|
| 1. Capital $1.000.000, causado impago $12.000, futuro $30.000. Recibido $1.000.000. | Bloquear el cierre insuficiente. Si llega $1.012.000, cerrar con capital e interés causado en cero, excluir $30.000 futuros. | Cerrar con $1.000.000 solo si se autoriza y contabiliza por separado la extinción de $12.000. | No mostrar paz y salvo mientras falte causado. El cobro real de $12.000 daría $9.600 y $2.400. No repartir una condonación como recaudo. |
| 2. Saldo de capital $500.000, vencidos $90.000 de capital y $10.000 de interés. Recibido $150.000. | Bloquear extraordinario directo. Regularizar $100.000 primero, capital restante $410.000 y $50.000 disponibles. | Tras nueva simulación y regla aprobada, aplicar otros $50.000 a capital y bajar a $360.000, sin nuevos cargos en el ejemplo. | El portal debe distinguir mora saldada y nuevo calendario. Solo $10.000 de interés generarían $8.000 y $2.000. No refinanciar atrasos de oficio. |
| 3. Anticipado $30.000, devengado $12.000 ya pagado, capital $500.000. | Bloquear la reproyección, conservar el plan y revisar la diferencia de $18.000. | Si procede crédito a liquidación, cancelar con $482.000 nuevos y $18.000 de crédito, o cobrar $500.000 y devolver $18.000 una sola vez. | Mostrar el crédito y su aplicación. Si ya hubo reparto, ajustar $14.400 y $3.600 contra el original, con base contractual expresa. |
| 4. Última cuota de capital $100.000,37 y recibido $100.000. | Cobrar exactamente $100.000,37 para cerrar. Con $100.000, un parcial permitido deja $0,37 pendientes. | Un ajuste autorizado de $0,37 llevaría el saldo a cero con asiento independiente. En exceso de $0,63 conservar ese disponible. | Mostrar centavos, sin tolerancia oculta. No generar interés ni reparto ficticios. Definir responsable del residual y regla de redondeo. |
| 5. Ingreso $260.000 y deuda exigible total $236.607. | Mantener $23.393 disponibles en el ingreso después de aplicar $236.607. | Devolución soportada de $23.393 o traslado autorizado a otra deuda de $50.000 que quedaría en $26.607 si fuera solo capital. | No duplicar el banco ni mover entre titulares por similitud. Mostrar el destino. El excedente no genera reparto por sí mismo. |
| 6. Capital $200.000 e interés $10.000. A paga $50.000 y B $60.000. Quedan $100.000 de capital. | No invertir A aislado. Al compensar B quedarían $160.000 de capital. Al invertir A después, $200.000 y $10.000 de interés. | Con procedimiento autorizado y fechas compatibles, reaplicar solo B, $10.000 de interés y $50.000 de capital. Quedan $150.000 de capital y A disponible. | Reconstruir calendario, portal y reparto de ambas fechas. Restituir $8.000 y $2.000 del original y reconocerlos en B solo si sigue el mismo convenio. No editar el pasado. |

## Preparación de una operación futura

1. **Inventario.** En QA se contaron ocho obligaciones autorizadas no legadas DAILY_30, siete en el ámbito general y una en la excepción. La existencia de una cuota histórica se comprobó aparte. Ninguna cifra representa producción. Antes de una intervención obtener, en una transacción de solo lectura y por institución, la versión autorizada, autorización local, regla de causación, moneda, amortización y saldo, aplicaciones íntegras, último asiento y fecha, política vigente a cada ingreso, evidencias y disponible. Separar las no legadas compatibles de las excepciones por legado, causación distinta, hueco de vigencia, reglas históricas, cuota íntegra obligatoria o reproyección. No asignar la general a casos ambiguos.
2. **Pausa y respaldo.** Registrar SHA, flags por proceso, unidades y temporizadores activos. Drenar web, escritores, colas y despachos y bloquear nuevas confirmaciones. Respaldar PostgreSQL y privados en el mismo corte, cotejar manifiesto y restaurar aparte. Reproducir sobre copia desidentificada con la carga prevista. Si el grafo efectivo desde 0041 no contiene exactamente 0042, 0043 y 0044, parar y revisar. Probar precontrol, unicidad bancaria, líneas, saldos, vínculos y huellas antes de continuar.
3. **Cambio sin activación.** Con aprobación independiente futura, aplicar migraciones bajo pausa, recoger estáticos y recargar los procesos con ambos flags apagados. Exigir plan vacío, salud 200, permisos correctos y mismo saldo por ingreso, obligación, período, tablero, Cartera y portal. Confirmar cero cambios de notificaciones. No copiar la regla ni las credenciales de QA.
4. **Vigencia y apertura.** Inventariar políticas existentes antes de registrar una general versionada. Mantener reglas históricas intactas. Registrar únicamente excepciones aprobadas y verificar por fecha bancaria sin reclasificar asientos. Detener el piloto antes de cambiar de modalidad. Habilitar el régimen ordinario y después el maestro solo dentro del alcance autorizado y con los procesos alineados. No usar un encendido global como sustituto de una autorización de caso único.
5. **Caso real posterior.** Cotejar de nuevo con Operaciones los dos originales, cuenta y referencia, evidencia bancaria, ausencia de duplicados, calendario, fecha de autorización, saldo y vigencias. Confirmar admisión de parciales e interés primero con alcance y responsables vigentes. Una aprobación histórica de cuota completa no cubre este caso. Para cada ingreso reutilizar su identificador y una clave por operación. Si se autoriza el régimen de caso único, designar solo el primero y cambiar la designación únicamente después de conciliar. Exigir $200.000 pendientes tras el primero y $0 tras el segundo, sin alterar la cuota 2. Ante respuesta ambigua consultar por clave antes de repetir. Cerrar al terminar y auditar. Esta comprobación no autoriza habilitar el piloto, aplicar pagos ni crear un convenio.
6. **Recuperación.** Detener inmediatamente todas las vías si hay una diferencia. Antes de abrir escrituras y sin cambios nuevos se puede recuperar la copia coherente con su código y privados y repetir salud y huellas. Desde la primera escritura no representable por el esquema anterior, incluidos vínculos tardíos, políticas directas o asientos ordinarios, no degradar ni restaurar encima de hechos posteriores. Preservar el corte nuevo, reconstruir aparte, conciliar y corregir hacia adelante. Solo compensar el último movimiento admisible con permiso, evidencia, vista previa y clave propia. Si existen dependencias detener y escalar. Reactivar exclusivamente el estado autorizado tras verificar totales y avisos por destinatario.
