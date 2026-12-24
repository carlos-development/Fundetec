# Continuidad financiera · ensayo local de 0044

La ventana A sigue en 0041. Este paquete es para revisión antes de una nueva autorización. Nunca instalar las sondas de este paquete contra la versión de A. Nunca usar prior para respaldar una base con propiedad ya transferida.

## Composición

Base común `564773690c39658f898ef34325cf1b642eef7aa5`. Se conservan el motor, los seis SQL y las tres migraciones de `f3e251aad58b29747c6c6a9c2d84f6a34c4f012b`. Sobre ese árbol se superponen los componentes de `b984fbc7298bfe2eb2764957e4a28628a2abefe9` y se ajustan exclusivamente las sondas y documentación de respaldo. El cálculo, los datos financieros y las vistas no se modifican respecto del PR financiero.

La aplicación y el lector importan el mismo predicado SCHEMA_SQL. Se exigen las cuatro migraciones nominales desde 0041, las 131 tablas y los 18 disparadores de usuario activos. El control integral de privilegios y el inventario de funciones se verifican separadamente mediante transicion.sql y verificar.sql. El adaptador previo a la transferencia por peer conserva la exigencia de 0041 y queda excluido del flujo de respaldo futuro.

## Secuencia de la siguiente intervención

1. Fijar el SHA de integración revisado y su árbol. Cotejar el inventario con la instancia y verificar que no se haya movido la base. Mantener apagados Libro 2B y los avisos contractuales, con el piloto detenido. Conservar los avisos Bre-B, la auditoría y las copias institucionales.
2. Ensayar el cambio de versión en un entorno aislado con la misma barrera de entradas. La retención de A exige conservar el mismo SHA hasta reabrir. No reutilizarla para cambiar el checkout ni editar su fotografía. Requerir una barrera de despliegue independiente que sobreviva al cambio de versión, con exclusión de la ventana diaria y recuperación independiente. Verificar parada de todos los escritores, timers, trabajos en vuelo y sesiones antes del DDL.
3. Tomar y restaurar una copia nueva con la identidad restringida y los módulos originales de 0041. Cotejar huellas de finanzas, soportes, cola, secuencias y archivos privados. Conservar la ruta de retorno de código y módulos 0041. No usar como corte la copia de A.
4. Desde el candidato verificado exigir exactamente 0042_consolidar_recaudos, 0043_limite_ingreso y 0044_integridad_recaudos. Ejecutar migrate con sesión de mantenimiento y usuario efectivo de propiedad. La aplicación nunca debe recibir esta credencial. Al soltar todas las sesiones, ejecutar de nuevo transicion.sql con los mismos nombres e inventario y ON_ERROR_STOP. No regenerar los roles ni cambiar contraseñas.
5. Comprobar plan vacío, 157 migraciones, 131 tablas, 84 secuencias, 5 funciones y 18 disparadores. Verificar los controles de la matriz, incluida la tabla de vínculo con SELECT e INSERT y la secuencia con USAGE para ejecución. El lector solo tiene SELECT. Exigir verificar.sql con sesión de ejecución, sin propiedad ni DDL.
6. Instalar juntos los módulos revisados para 0044, actualizar la expectativa de SHA en los dos entornos de las unidades y revisar sus huellas. Verificar los estáticos, las sondas, la extracción y restauración restringidas y el cotejo de saldos, vínculos, evidencias y expedientes antes de abrir entradas. Reponer servicios y calendario en el orden controlado. Repetir controles HTTP y de identidad sin registrar movimientos.
7. Ante divergencias, contener. Conservar el corte previo, comprobar la versión efectiva y la posibilidad de retorno antes de reabrir. Una base parcialmente migrada exige resolver el esquema. recuperar.sql solo cambia conexión y no revierte DDL. No usar el rol propietario como alternativa de ejecución. No restaurar encima del origen ni ejecutar un retroceso sin ensayo previo y aprobación.

## Límites del ensayo

Se probaron las migraciones y controles con PostgreSQL local desechable. La promoción requiere aprobación independiente, SHA definitivo y el ensayo del relevo de código con barrera externa en la siguiente ventana. No se ha modificado staging compartido, fusionado un PR ni instalado en el VPS ningún componente de 0044.
