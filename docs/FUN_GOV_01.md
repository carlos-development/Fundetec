# FUN-GOV-01 · Recaudos de Aprobado

Corte del 15 de diciembre de 2026. Candidato local para revisión. **Pendiente de validación en staging. No desplegado en producción.** Todas las cifras y evidencias de prueba corresponden a datos sintéticos. Este documento no autoriza un pago ni registra un convenio.

## 1. Punto de partida y revisión

Se revisaron las instrucciones del entorno, el contexto de diciembre, el roadmap educativo, el piloto, el Libro 2B, modelos, permisos, vistas, restricciones, servicios y pruebas. El directorio de coordinación estaba en `diseno/recaudos-breb` (1a190ac), con la comparativa de diseño sin seguimiento. Había 36 ramas locales, 36 worktrees, seis árboles con cambios y ningún stash. Se preservaron. El fetch actualizó `origin/main` de 994e816 a `564773690c39658f898ef34325cf1b642eef7aa5`. Esta última es la base de la rama aislada `feature/consolidacion-recaudos-aprobado`. No se consultó producción. El estado del 14 de diciembre es una referencia histórica.

| Área | Hallazgo y decisión |
|---|---|
| Bre-B y registro directo | Existentes y verificados. Se conservan el receptor versionado, la confirmación bancaria, los escaneos, el acceso privado y las dos maneras de originar un reporte. La referencia confirmada identifica dinero junto con la cuenta receptora. |
| Identidad y concurrencia | Un registro manual podía devolver como éxito un ingreso de otra obligación. La excepción de confirmación podía conducir al expediente equivocado. Ahora ambos servicios cotejan fotografía contractual, monto y fecha antes de reutilizar la identidad. |
| Evidencias | Faltaba asociar un reporte tardío sin repetir la conciliación. Se añade una relación trazable y se protege también en la limpieza de QA. |
| Gobierno | El flujo anterior presuponía varios actores, alcances explícitos y piloto. Se añade una vía directa para un administrador real, separada de los procedimientos históricos. |
| Aplicación | Existían el calendario amortizado, los pagos íntegros históricos, el libro de movimientos, la simulación firmada y la compensación. La vista previa consumía todo el disponible. Ahora admite tramos y se valida de nuevo al confirmar. |
| Cartera y portal | Un abono podía dejar visible el importe original como siguiente cobro. Se calcula el pendiente neto y se distingue el calendario contractual de la proyección. |
| Reparto y contratación | Se reutilizan los convenios versionados, la recuperación prioritaria, el redondeo por ingreso, el motor contractual y la originación existentes. No se cambiaron tasas, simulador, contratos, CSS ni el diseño integral. |

## 2. Arquitectura y recorrido

1. En Recaudos, consultar reportes o registrar un ingreso directo sobre una obligación autorizada. Un comprobante por sí solo nunca crea dinero. Contrastar titular, obligación, cuenta, fecha efectiva, referencia y monto con el banco. Justificar diferencias. La vía manual requiere evidencia bancaria segura y no exige recibo del estudiante.
2. Comparar coincidencias. Si ya se recibió ese dinero, abrir el reporte y usar **Asociar sin crear otro ingreso** con motivo y confirmación. El vínculo apunta al original y conserva ambos soportes, fecha y operador. Nunca sumar por el número de reportes.
3. Sobre el ingreso confirmado, seleccionar modalidad y, opcionalmente, importe. El blanco utiliza el disponible completo. Para completar una cuota con un ingreso mayor, seleccionar solo el saldo de esa cuota. La vista previa separa recibido, disponible, seleccionado, aplicado, componentes, pendiente, próximo vencimiento, excedente y plan. Un escenario sin política sirve solo para simulación.
4. Confirmar con motivo. Se comprueban identidad, permiso, política por fecha bancaria, modo operativo, soporte, integridad contractual y disponibilidad. Se bloquean filas, se reproduce el cálculo y se coteja la vista firmada. Una vista vencida o diferente se descarta. La misma clave y contenido válidos recuperan el movimiento existente. La clave con otro contenido se rechaza.
5. Revisar el libro del ingreso y el detalle en Cartera. La compensación aparece por separado. El saldo disponible es el recibido menos capital e intereses netos. Los importes históricos se leen una sola vez. El hash de los antecedentes detecta alteraciones del punto de partida.
6. El convenio comercial se resuelve por fecha bancaria original sobre aplicaciones netas, con acumulado anterior al período. Los intereses futuros excluidos y el disponible no se reparten. Sin convenio se conserva **Sin política aprobada**. La regla 20/80 con recuperación prioritaria de programa se ensayó solamente con convenios ficticios.

**Estados.** Reportado y pendiente de verificación describen el comprobante. Una coincidencia o diferencia abre revisión, sin fusión. Rechazado y asociado son resoluciones del reporte. Confirmado describe recepción bancaria. Sin aplicar, parcial y completo se derivan de los importes netos. Compensar revierte el efecto financiero de una aplicación y puede dejar el ingreso parcialmente aplicado. Una devolución bancaria requiere evidencia propia.

### Defensas A–H

| Caso | Respuesta y evidencia local |
|---|---|
| A. Reporte primero | Se muestran los reportes por revisar en el alta. Reutilizar el confirmado devuelve el mismo ingreso. |
| B. Banco primero | Asociación posterior con cotejo y actor. Un reintento idéntico conserva un vínculo, sin aplicación ni nuevo aviso de ingreso. |
| C. Archivo repetido | SHA-256 permite advertir del mismo soporte. No es clave financiera de unicidad. |
| D. Carrera | Unicidad en cuenta y referencia, bloqueos de solicitud y cuenta, clave de reintento y límite en PostgreSQL. Carreras de alta, confirmación, aplicación y compensación en conexiones separadas. |
| E. Mismo monto y día | La advertencia admite confirmar un movimiento distinto con otra referencia. |
| F. Otra obligación | Conflicto genérico sin devolver datos ni enlaces de terceros. La carrera entre instituciones exige un éxito y un conflicto. |
| G. Ingreso parcialmente usado | La vista y el motor limitan al disponible. El disparador rechaza un sobregiro incluso si la cabecera aritmética cuadra. |
| H. Referencia o fecha cambiada | Revisar ingresos de la misma obligación y cuenta por monto o huella incluso con fecha diferente. Se priorizan evidencia y fecha coincidentes. Si todos los identificadores cambian, solo el cotejo bancario puede resolver la identidad. No hay deduplicación automática por parecido. |

## 3. Reglas, roles y transición de modo

**Implementada y probada.** En Políticas del libro, un superusuario activo configura una versión general o una excepción institucional con fecha inicial, reglas y confirmación. Se conserva la versión anterior. El sistema registra actor, instante, versión y valores, sin simular aprobaciones. No hay vencimiento periódico. La última versión iniciada a la fecha bancaria determina la vigencia. Una regla institucional prevalece y un hueco en una política histórica no autoriza recurrir a la general. No se permite modificar por retroactividad una asignación ya contabilizada. Un alcance con políticas históricas exige transición específica antes de cambiar de régimen.

El superusuario activo registra autorización `SUPERUSER` sin evento de alcance inventado. Se mantienen controles de integridad, confirmación y seguridad. Los operadores ordinarios conservan permisos y alcances por institución y acción, incluida la independencia al compensar. Las cuentas inactivas, una solicitud manipulada y el intento de aplicar con permiso de solo consulta se rechazan. Las versiones de receptor y los convenios continúan en sus administradores existentes.

| Configuración | Resultado |
|---|---|
| `FINANCIACION_EDUCATIVA_LIBRO_ORDINARIO=false` | Transición desactivada por defecto. Se conservan la vía íntegra anterior y los controles del piloto para Libro 2B. |
| Ordinario activo y `FINANCIACION_EDUCATIVA_LIBRO_ENABLED=false` | Pausa financiera. No se permite usar la vía íntegra como atajo. |
| Ambos activos y piloto activo | Bloqueo. No se admiten dos regímenes simultáneos. |
| Ambos activos y piloto detenido | Una sola vía del libro, sujeta a permiso, política, contrato, disponibilidad y evidencia. No exige designar cada ingreso. |

La política general puede afectar a varias instituciones sin política propia. Antes de activarla se debe inventariar el universo contractual compatible y las excepciones. El interruptor maestro sigue siendo necesario. Una versión sintética no es válida en producción.

## 4. Matriz financiera

| Modalidad y clasificación | Comportamiento |
|---|---|
| Parcial y tramos sucesivos · implementada y probada | Desde $0,01 hasta el disponible, interés contractual primero y luego capital en orden de vencimiento. Admite varios ingresos sobre la misma cuota. |
| Íntegra · existente y verificada, ampliada y probada | Coincidencia exacta con lo que queda. La política especial de cuota contractual conserva sus restricciones de ingreso íntegro y máximo de vencidas. |
| Varias y anticipadas · existente y verificada | La modalidad parcial recorre cuotas y puede dejar incompleta la última. Pagar antes consume interés programado. Se preserva el límite de anticipos aun cuando la fila sale del calendario pendiente. |
| Extraordinario a capital · implementado y probado para DAILY_30 compatible | Se muestran y atienden primero los intereses causados pendientes. Solo el resto reduce capital. El motor conserva cuota, reduce plazo y ajusta la última. Dos tramos el mismo día conservan los días residuales del período. |
| Liquidación anticipada · implementada y probada | Principal real más intereses exigibles a fecha bancaria. Se excluye el futuro y se muestra ahorro. Una simulación no cierra el contrato. Se rechaza un faltante de un centavo. |
| Excedente · parcialmente implementada | El exceso queda en el ingreso, visible y reutilizable sobre el saldo de esa obligación si procede. Una devolución, traslado o disposición final requiere su propia operación autorizada. |
| Compensación · implementada y probada | Vista firmada, confirmación y motivo breve. Solo inversión íntegra del último movimiento sin sucesores, una vez. El mismo administrador puede realizarla. Se conserva el original y se revierte el reparto neto. |
| Cartera y portal · implementada y probada | Pendiente neto, capital, intereses, próxima cuota y proyección separados del plan guardado. La consulta vigente no sustituye una reconstrucción histórica del libro ampliado. |
| Cambio de asociación, corrección de dato bancario o cadena dependiente · parcialmente implementada | El vínculo resuelve reportes adicionales. No edita un ingreso confirmado ni traslada pagos. Se bloquea la corrección retroactiva con sucesores. |
| Capital puro con intereses exigibles o condonación · pendiente de decisión financiera | Sin condonación implícita. Solo procede cerrar con capital si no queda interés exigible y no existe otro bloqueo. |

**Límites y decisiones.** Se conservan `RETROACTIVE_REVIEW_REQUIRED` para un corte anterior al último movimiento, `OVERDUE_PRINCIPAL_REVIEW_REQUIRED` para capital con atraso y `PREPAID_INTEREST_REVIEW_REQUIRED` si una reproyección perdería un anticipo. Para estos casos decidir respectivamente entre reconstrucción auditada o mantener el bloqueo, normalización previa o refinanciación explícita, y esperar al vencimiento o reconocer un crédito por interés no devengado. `RESIDUAL_CENTS_REVIEW_REQUIRED` protege el principal que el motor al peso no puede conservar. Queda elegir si ajustar explícitamente la última cuota en centavos. `INSTALLMENT_AMOUNT_MISMATCH` exige saldo exacto y `PAYOFF_SHORTFALL` evita un cierre incompleto. Usar parcial o completar la diferencia. Cualquier exoneración futura exigiría una línea de ajuste documentada distinta del pago recibido. No se añadieron multas, intereses de mora, cambios de tasa ni una alternativa de reducción automática de cuota.

## 5. Demostración Jowalth sintética

Contrato de seis meses generado con valor de programa de $1.200.000 y capital financiado de $1.371.253. La prueba registra primero el segundo ingreso y contabiliza por fecha efectiva. Las cifras en pesos colombianos son exactas.

| Fecha bancaria | Ingreso | Interés | Capital | Pendiente cuota 1 | Capital pendiente |
|---|---:|---:|---:|---:|---:|
| Inicial | — | — | — | 236.607 | 1.371.253 |
| 01/12/2026 | 36.607 | 13.713 | 22.894 | 200.000 | 1.348.359 |
| 11/12/2026 | 200.000 | 0 | 200.000 | 0 | 1.148.359 |
| Total aplicado | **236.607** | **13.713** | **222.894** | **0** | **1.148.359** |

Tras el primero, el segundo sigue íntegro y sin movimientos. Portal y Cartera indican $200.000 pendientes. Tras el segundo, el tablero muestra dos ingresos confirmados, $236.607 aplicados y $0 disponibles. El saldo contractual restante con intereses programados es **$1.183.039**. La siguiente cuota conserva el identificador e importe contractual. Se cotejaron ambos ingresos originales, todo el calendario y el conteo del outbox antes y después. El reintento del primer tramo recupera el mismo movimiento.

Prueba ejecutable en [test_consolidacion_recaudos.py](../financiacion_educativa/tests/test_consolidacion_recaudos.py), método `test_dos_tramos_jowalth`. No se usaron expedientes, cuentas bancarias, convenios ni contactos reales.

### Commits revisables

| SHA local | Alcance |
|---|---|
| `e696bba` | Identidad, vínculos, protección de evidencias y migraciones. |
| `41879b7` | Gobierno directo, bloqueo, aplicación, reproyección y diagnóstico. |
| `8eb5ccd3d255bc6a4d4050e0bd7b7586b0f02cf6` | Integración de vistas y regresiones. Árbol de código probado. |

El diff de código y pruebas respecto a la base abarca 39 archivos, 985 líneas agregadas y 101 retiradas. `git diff --check` limpio. El commit de este informe solo añade documentación. Los tres commits forman un único candidato para migración y despliegue posterior. No promoverlos de manera independiente.

## 6. Revisión técnica y pruebas

La revisión comparó servicios de registro y confirmación, la excepción de duplicado, resolución por fecha y permisos, ejecución de importes, consultas ORM, protección de evidencias, rutas y plantillas y pruebas contra el árbol 5647736. Los cambios de expectativas exigen conflicto sin filtración entre obligaciones, rotulan importes pendientes y ejercitan restricciones de alcance con usuarios ordinarios. La administración directa tiene sus propias pruebas. No se añadieron dependencias de aplicación, importaciones de datos ni cambios de rutas públicas.

- `0042_consolidar_recaudos` crea el vínculo de evidencia con claves protegidas, añade el origen directo y habilita ámbito general con restricciones de procedencia, versión y vigencia inicial. Conserva las filas históricas.
- `0043_limite_ingreso` instala en PostgreSQL los disparadores de inserción `libro_disponible` y `cuota_disponible`. Bloquean el ingreso, impiden mezclar las dos vías, limitan por aplicado neto y cotejan la compensación con el original. Los servicios siguen siendo responsables del calendario y de la autorización. SQLite omite estos disparadores y no acredita concurrencia.
- En la base desechable se ensayó 0041 → 0043 → 0041 → 0043. El plan desde 0041 constó de esas dos migraciones. Se verificaron ambos disparadores, `check`, `migrate --check`, `migrate --plan` vacío y `makemigrations --dry-run --check` sin diferencias. No degradar un entorno que ya contenga vínculos o políticas generales.

### Resultados reproducibles

PostgreSQL 16 local, archivos sintéticos de prueba, correo en memoria, entrega real desactivada, PBKDF2 reducido a 1.000 iteraciones únicamente en el intérprete de pruebas. Edge mediante Playwright sin JavaScript en 375, 390 y 1440 px. Se probaron libro, cuatro vistas previas, tablero, seguimiento y proyección contabilizada. Las ocho rutas respondieron 200 y las 24 combinaciones no desbordaron la página. Se bloqueó la carga de recursos web externos. Estas comprobaciones no corresponden a dispositivos físicos ni al VPS.

| Módulos de la primera corrida completa | Pruebas aprobadas |
|---|---:|
| Anexos, originación E2E, notificaciones Bre-B, portal operativo, reparto de capital y navegador | 65 |
| Gobernanza, Bre-B y consolidación | 83 |
| Ingresos de Operaciones, piloto integral, unidad de servicio, simulador y Cartera | 66 |
| Obligaciones, portal del estudiante, experiencia de recaudos y tablero | 94 |
| Libro, caso único y aplicación íntegra | 60 |
| **Total antes de la regresión adicional** | **368** |

La caracterización inicial larga coincidió con la edición del código. Su proceso mezcló el módulo anterior de gobierno con el comando de diagnóstico nuevo y omitió navegador. Se excluyó del conteo. El diagnóstico de solo lectura y el navegador pasaron en procesos nuevos. Las pruebas descubrieron también que la limpieza de QA debía preservar los nuevos vínculos. Se corrigió y volvió a probar.

Una prueba adicional reprodujo $7.473 de interés proyectado en vez de $4.484 al separar un abono de $400.000 en $250.000 y $150.000 el mismo día. El período volvía a 30 días. Ahora se guarda el inicio del período por separado del último corte y se coteja el plan completo contra el abono único. Se repitieron también los cotejos de huella, fecha cambiada y el bloqueo común de las vías de política.

**Cierre del candidato de código 8eb5ccd.** El 15/12/2026 se ejecutaron juntos los 21 módulos detallados abajo. Django encontró y ejecutó **369 pruebas en 598,252 segundos. Resultado OK, cero errores, fallos u omisiones.** Se usó `PGOPTIONS=-c jit=off` solo en ese proceso. La batería enfocada de 73 pruebas de consolidación, Libro y seguimiento también pasó con JIT activo en 755,885 segundos. Se repitieron dos grupos de 60 y 85 pruebas después de ajustar los avisos y el bloqueo de las políticas. Los grupos solapan la suite final y no se suman al total. Es una suite enfocada, no todo el repositorio.

Para reproducir, usar una base de pruebas PostgreSQL exclusiva, almacenamiento temporal, correo local y `DEPLOYMENT_ENVIRONMENT=test`. Definir `EDU_PLAYWRIGHT_MODULE` con Playwright local, Edge instalado y rutas temporales separadas en `EDU_LEDGER_SCREENSHOTS` y `EDU_BREB_EMAIL_PREVIEWS`. Ejecutar con el intérprete del proyecto y verificar que no haya omisiones.

```powershell
$modulos = @(
    'anexos_matricula'
    'flujo_automatico_e2e'
    'notificaciones_pagos_breb'
    'portal_operaciones_recaudos'
    'reparto_capital'
    'libro_pagos_browser'
    'gobernanza_libro'
    'recaudos_breb'
    'consolidacion_recaudos'
    'ingreso_operaciones'
    'piloto_integral_libro'
    'recaudos_production_unit'
    'simulador_educativo'
    'seguimiento_cartera'
    'dashboard_obligaciones'
    'portal_estudiante'
    'recaudos_ux'
    'tablero_recaudos'
    'libro_pagos'
    'piloto_caso_unico'
    'aplicacion_cuotas'
)
$etiquetas = $modulos | ForEach-Object { "financiacion_educativa.tests.test_$_" }
python manage.py test @etiquetas --noinput
```

## 7. Staging propuesto y transición posterior

1. Registrar SHA, grafo, respaldos verificables de base y archivos, configuración y estado de los procesos. Cotejar migraciones, permisos para la función y bloqueos. Aislar el buzón, desactivar reenvíos y usar únicamente contratos sintéticos. Si la base diverge de 0041, revisar el grafo antes de migrar.
2. Aplicar las dos migraciones con escritores detenidos. Comprobar disparadores, login, salud y diagnósticos. Con interruptores desactivados cotejar totales históricos por ingreso, obligación, fecha efectiva y período. No crear aperturas de saldo ni replicar movimientos.
3. En QA, detener el piloto, seleccionar modo ordinario con maestro apagado y comprobar bloqueo de ambas vías. Configurar versión sintética general y excepción íntegra. Probar permisos normales y administrador. Habilitar el maestro únicamente en esa instancia de QA.
4. Repetir el caso de dos ingresos en orden de registro inverso. Verificar el primer tramo antes del segundo, calendario, contrato, evidencias, outbox, seguimiento, cuota y reparto. Probar dos operadores, dos instituciones, versiones por fecha y reintento de vista obsoleta. Comprobar que una compensación resta una vez y que no se envía un segundo aviso. Repetir en móvil y escritorio con las sesiones reales de QA.
5. Medir consultas de Cartera y tablero con volumen representativo y el planificador del entorno. Se observaron consultas lentas en QA con JIT. El bloqueo de control compartido serializa las confirmaciones. Medir espera y contención antes de aumentar volumen. Validar si alguna entidad reutiliza referencias y qué identidad estable aporta su extracto. No relajar la clave actual sin esa comprobación.
6. Solo tras revisión independiente de resultados y autorización futura, preparar el cambio productivo con copia verificada, versión compatible y parada de escrituras. Inventariar excepciones y planes legados. Confirmar por separado política y convenio. No heredar políticas sintéticas. Probar primero el estado de pausa, validar el modo efectivo en cada proceso, y conciliar por ingreso antes de ampliar el uso. No hay activación implícita en la migración.

## 8. Recuperación y correcciones

- Para detener nuevas aplicaciones ordinarias mantener ordinario seleccionado, apagar el maestro y verificar el estado efectivo tras recargar los procesos. Impedir escrituras durante cambios de versión o de modo. No volver a la ruta íntegra con pagos del libro pendientes de cotejo.
- Antes de registrar datos nuevos, comprobar respaldo, detener escritores y, solo si el esquema y los datos lo permiten, revertir 0043 y 0042 hasta 0041 y recuperar el SHA de origen. Esta ruta se ensayó en una base aislada sin datos de la nueva modalidad.
- Después de operar, conservar el esquema y el libro. No borrar vínculos ni degradar a código que ignore las asociaciones o las reglas directas. Mantener pausa y aplicar una corrección compatible. Una restauración de contingencia debe hacerse primero en aislamiento y reconciliar todos los movimientos posteriores al respaldo, archivos y avisos antes de reabrir.
- Para un error sin sucesores, comprobar saldo antes y después en la vista previa, confirmar una vez, revisar movimiento inverso, aplicación neta y reparto. No se registra salida de banco. Si existen sucesores, bloquear el caso, reconstruir en copia aislada desde el último estado válido por fecha bancaria y secuencia, comparar calendario, intereses, saldos, avisos y reparto. Exigir una implementación específica de reversos dependientes y reaplicación idempotente antes de intervenir. No encadenar compensaciones manuales ni editar filas.
- Ante cuenta, obligación o datos bancarios erróneos, conservar originales y detener la aplicación. Un cambio de asociación financiera, una devolución y una disposición de excedente precisan trazas distintas. No reutilizar el vínculo de evidencia para mover fondos entre contratos.
