# FUN-GOV-04 · Identidades PostgreSQL y salida controlada

El cambio afecta a PostgreSQL y a la operación del servicio. Admin sigue siendo el superusuario de Django. No hay una aprobación de negocio implícita, ni se modifica el motor financiero, ni se autoriza una puesta en servicio. El PR sigue sujeto a revisión.

## Identidades y herramientas

Se usa una sola conexión de aplicación compartida por los procesos del mismo despliegue. La propiedad del esquema no es necesaria para la administración de Django.

| Perfil técnico | Capacidad | Límite |
|---|---|---|
| Propiedad | Base exclusiva, tablas, secuencias dependientes y funciones de disparador | Sin LOGIN. El esquema público permanece en pg_database_owner o en el propietario revisado. |
| Mantenimiento | LOGIN separado, NOINHERIT, SET de propietario solo con el rol autorizado. La conexión de migración entra con ese rol en la base objetivo. | Usar exclusivamente durante mantenimiento y recuperación. El aprovisionamiento inicial necesita DBA. |
| Ejecución | CONNECT, USAGE del esquema, permisos de la matriz y USAGE de secuencias que respaldan altas | Sin membresías, propiedad, DDL, TEMP, TRIGGER, TRUNCATE o permisos de replicación. |
| Respaldo | CONNECT, USAGE del esquema, SELECT de tablas y secuencias. Permite pg_dump sin propiedad. | Sin escritura, restauración ni acceso a otras bases por diseño de pg_hba. Los archivos privados necesitan lectura del sistema operativo por separado. |

Usar identidades exclusivas de la base. Las membresías son globales al clúster. Enrutar las cuatro conexiones solo al destino previsto con reglas de autenticación por base y servicio. Examinar también los permisos PUBLIC de otras bases. Evitar reutilizar un rol existente o confiar en su nombre. Los scripts gestionan roles identificados por su marca de instalación. No aceptan roles externos con el mismo nombre. El DBA revisa la identidad anterior y las ACL ajenas antes de ejecutar. La cuenta anterior permanece disponible para un retorno de conexión acotado, sin propiedad en el destino.

Archivos en [deploy/postgresql](../deploy/postgresql). Compatibles con PostgreSQL 16 y psql 16, con esquemas 0041 y 0044 del proyecto. Ejecutar desde ese directorio, con PGSERVICE y pgpass bajo custodia. Ninguna clave pasa por la línea de comandos ni por el repositorio. Los nombres de variables siguientes son marcadores de inventario. La tabla temporal de `matriz.sql` constituye una lista cerrada. Cambiarla bajo revisión al incorporar nuevas tablas.

- `transicion.sql` incluye la matriz y `controles.sql`. Usa una transacción, rechaza sesiones de cliente concurrentes y deriva la propiedad de las secuencias desde sus tablas. No cambia otros objetos del propietario anterior. El rol técnico de respaldo nuevo se crea sin clave, igual que los otros LOGIN. Provisionar secretos mediante el mecanismo de custodia antes de abrir tráfico. Nunca usar autenticación trust de red.
- `verificar.sql` comprueba desde la conexión de ejecución la identidad efectiva, catálogo y capacidades peligrosas. Repetir para cada proceso y para cada versión. Verificar por separado acceso de respaldo, permisos de archivos y estado de tareas.
- `recuperar.sql` permite al login previo heredar temporalmente los derechos limitados del rol de aplicación con SET deshabilitado. Exige drenar todas las sesiones. Es una recuperación de conexión, no una restauración. El retorno a normal retira el acceso temporal. Si falta DML, corregir la matriz bajo revisión. No volver a conceder propiedad.
- `negativas.sql` exige un laboratorio con nombre reservado, una conexión de ejecución y asientos sintéticos. Lanza rechazos controlados y termina en ROLLBACK. Nunca usar en un servidor compartido.

```sh
# Solo con el inventario y PGSERVICE configurados por el operador.
psql -X -v target="$BASE" -v owner="$PROPIETARIO" -v legacy="$ANTERIOR" \
  -v maint="$MANTENIMIENTO" -v runtime="$EJECUCION" -v backup="$LECTURA_COPIA" -f transicion.sql
# En una sesión nueva de aplicación
psql -X -v target="$BASE" -v runtime="$EJECUCION" -f verificar.sql
# Solo si falla la conexión. Sesión DBA con clientes drenados.
psql -X -v target="$BASE" -v legacy="$ANTERIOR" -v runtime="$EJECUCION" -v mode=fallback -f recuperar.sql
# Retirada tras corregir la conexión y volver a drenar
psql -X -v target="$BASE" -v legacy="$ANTERIOR" -v runtime="$EJECUCION" -v mode=normal -f recuperar.sql
```

Las altas y los bloqueos se distinguen de las actualizaciones de importes. Para las filas de libro y soportes que se bloquean se utiliza UPDATE de una columna identificadora. En 0044 el disparador de inmutabilidad rechaza su modificación incluso sin cambiar el valor. Un rol de aplicación puede ejecutar el DML de los procesos que lo comparten. La política comercial, la identidad del operador y el alcance de la sesión continúan siendo responsabilidades de Django. Mantener en secreto la conexión. Los disparadores de integridad no sustituyen la autorización de cada petición.

## Matriz de verificación por proceso

| Proceso | Acceso funcional | Comprobación |
|---|---|---|
| Web y Admin | Sesión, usuario, grupos, permisos, registro administrativo, instituciones, configuración y altas | Inicio y cierre de sesión, índice de Admin, políticas, convenio sintético y autorización por perfil |
| Portal y originación | Solicitudes, participantes, consentimientos, contratos y cronogramas | API, continuación, versión, firma simulada y consulta de saldo |
| Worker educativo | Cola, etapas, artefactos, eventos, versiones y firma | Reclamo, reanudación, error, webhook y repetición en QA |
| Escáner y comprobantes | Alta de evidencia, bloqueo de archivo y ciclo de intentos | Escaneo, confirmación y reintento. El intento debe poder actualizarse sin editar el archivo |
| Outbox y recordatorios | Intención, lease, actualización de estado, cadencia, deduplicación | Transporte de prueba, errores, recuperación, diagnóstico y dry-run |
| Recaudos, Cartera y Libro | Lectura de contrato, bloqueo, inserción de ingresos y asientos, líneas e historial | Consulta, aplicación íntegra, parciales, compensación, asociación tardía, concurrencia y controles de pausa |
| Módulos compartidos | ACL por tabla de cuentas, autenticación social, créditos, contratistas, perfiles y programación | Comprobar ACL completas y rutas habilitadas antes de abrir la ventana. No extrapolar pruebas educativas a todas las operaciones de otros productos |
| Copia y recuperación | Lectura de catálogo, tablas, secuencias y privados. Restauración con identidad de administración en un destino nuevo | pg_dump, cotejo de manifiesto, restauración, nueva conexión y recuperación de evidencia |

## Secuencia de intervención futura

**A · Identidades sobre 0041.** Preferir una ventana independiente. Mantener las funciones financieras apagadas. Inventariar sesiones, pg_hba, conexiones externas, servicios y temporizadores, propietario, roles efectivos, atributos, herencia, SET, permisos de PUBLIC, ACL por defecto, funciones y disparadores. Comparar todos los objetos con la matriz y comprobar la ruta de recuperación. Registrar el SHA, huellas, esquema y configuración anterior. Verificar respaldo cifrado y restauración previa. Preparar cierre independiente y drenar escritores, temporizadores y clientes, incluidos procesos en espera. No interferir con una ventana de copia. Ejecutar la transición como DBA, establecer secretos separados y comprobar el estado efectivo en una conexión nueva. Conservar el respaldo anterior hasta comprobar la nueva conexión de copia.

**B · Verificación con la aplicación vigente.** Cambiar la conexión de los cuatro servicios y el programador de recordatorios. Reiniciar conexiones persistentes y comprobar cada rol efectivo, salud, búsquedas, login, archivos y estados de colas. Comprobar el servicio de copia con su credencial de solo lectura, restaurarlo aparte y verificar la automatización. Probar escrituras de negocio solo en QA. Ante un fallo de conexión usar el procedimiento de retorno y verificar cada proceso. Conservar evidencia del estado final antes de solicitar la siguiente ventana.

**C · Código y esquema.** Volver a drenar y respaldar. Usar el SHA aprobado y verificar el plan exacto 0042, 0043 y 0044, en ese orden. Comprobar session_user de mantenimiento y current_user de propiedad. Migrar, volver a ejecutar la matriz y validar el plan vacío antes de reconectar clientes. Las tablas nuevas no obtienen escritura automática. El nuevo propietario tampoco concede EXECUTE a PUBLIC por defecto. Actualizar estáticos y recargar servicios con identidad restringida.

**D · Compatibilidad.** Comparar huellas, saldos, evidencias y estados con el corte previo. Exigir salud estable, controles activos y régimen previo intacto. En QA verificar que con operación ordinaria seleccionada y maestro apagado se rechazan aplicación, compensación y confirmación de vistas previas. Registrar la clasificación contractual y revisar excepciones. Ninguna migración activa la operación.

**E · Configuración.** Admin configura directamente la regla general versionada de interés primero, indefinida y con inicio compatible con las fechas bancarias. Cotejar excepciones contractuales e institucionales. Mantener las seis modalidades especiales restringidas según [FUN-GOV-03](FUN_GOV_03.md).

**F · Activación.** Exige autorización separada. Comprobar control piloto detenido y uniformidad de configuración. Activar la vía ordinaria únicamente después de comprobar la pausa. Ante inconsistencias detener el maestro y los escritores, conservar la evidencia y cotejar el último hecho confirmado.

**G · Ingresos.** Bajo otra autorización, actualizar el corte y verificar identidad, disponibilidad, contrato y regla por fecha bancaria. Admin usa cada original en orden, con clave individual y vista previa vigente. Comprobar capital, interés, cuota restante y portal entre ambos. Ante ambigüedad localizar el resultado antes de reintentar. No fusionar ingresos ni introducir aprobaciones simuladas.

**H · Convenio.** Alta independiente únicamente con términos comerciales definidos, vigencia, porcentajes, recuperación y regla de redondeo. La ausencia de convenio no representa un reparto de cero.

**Límite de recuperación.** Antes de hechos incompatibles y con escrituras drenadas, restaurar en una base y directorio nuevos al mismo corte, reponer ACL y probar con conexiones independientes. Conservar originales y configuración hasta validar. Desde el primer hecho que 0041 no pueda representar, suspender escrituras y corregir hacia adelante. No ejecutar migraciones inversas sobre esos hechos.

Referencias de PostgreSQL 16 sobre [permisos de objetos](https://www.postgresql.org/docs/16/ddl-priv.html), [membresías](https://www.postgresql.org/docs/16/role-membership.html) y [privilegios por defecto](https://www.postgresql.org/docs/16/sql-alterdefaultprivileges.html).
