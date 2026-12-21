# Ventana A · preparación y retorno en PostgreSQL 16

El árbol operativo parte de main en `564773690c39658f898ef34325cf1b642eef7aa5` y funciona con el esquema 0041. No requiere desplegar el PR #39. Para transferir propiedad en la ventana A se necesitan exclusivamente los SQL revisados de ese PR, fijados a `f3e251aad58b29747c6c6a9c2d84f6a34c4f012b`. Repetir la revisión si cambia el inventario. No instalar pruebas negativas o migraciones posteriores en la instancia.

## Separación

El procedimiento anterior sustituía la llamada de libpq dentro del coordinador mediante una función que ejecutaba psql y pg_dump como administrador local. La nueva familia de unidades reemplaza ese coordinador y separa las conexiones. Conservar la instalación anterior hasta comprobar la nueva, sin dos calendarios activos para el mismo destino. La invocación heredada del empaquetador queda disponible para la copia **previa** en una unidad distinta. El punto de entrada de captura nueva siempre requiere el lector. Un fallo no invoca el empaquetador anterior.

- `window.py` coordina systemd, verifica el SHA, la salud, el estado del grupo de escritores y las dos horas de cierre. Usa el bloqueo de despliegue y una fotografía persistente de la ventana. No recibe secretos de base.
- `probe.py` utiliza el entorno de la aplicación y psql con passfile anónimo de memoria. Requiere que coincidan el destino, el login esperado y el puerto. Admite URL PostgreSQL de loopback sin opciones adicionales. Si la instancia utiliza otras opciones, detenerse y revisar la equivalencia. Comprueba 0041, piloto, maestro y trabajos en curso.
- `capture.py` solo se ejecuta con una ventana registrada y coordinador activo. `reader.py` usa un servicio libpq explícito sobre socket local. El volumen de destino y el directorio privado deben estar separados. Cada volcado debe observarse en pg_stat_activity con un marcador aleatorio exclusivo del hijo, en la base prevista, como lector sin propiedad ni superusuario. Un proceso demasiado breve para observarlo no publica. Se verifican trabajos y sesiones antes y después y los escritores de nuevo tras cifrar.
- El servicio de respaldo usa una identidad de sistema sin acceso de escritura a la raíz privada. Solo debe leerla. Asegurar lectura de HEAD del checkout desde ese usuario. Reservar un **nuevo** StateDirectory para evitar que systemd cambie la propiedad de archivos de copias anteriores. Comprobar el espacio tanto para temporales como para el paquete, sin rotar ni trasladar copias.
- El estado persistente no incluye secretos. Tras la muerte de un proceso que mantenía flock, se libera su descriptor. El bloqueo externo de despliegues y la prohibición de otra intervención mientras exista window.json siguen siendo obligatorios.

## Plantillas para revisión

Estos comandos solo renderizan archivos. Usar un directorio nuevo fuera de la aplicación y rutas controladas por administración. No ejecutar cambios de instancia sin autorización.

```bash
python3 deploy/postgresql/render_hba.py --database "$BASE" --owner "$PROPIETARIO" \
  --maintenance "$MANTENIMIENTO" --runtime "$EJECUCION" --reader "$LECTURA_COPIA" > "$PREFIJO_NUEVO"
python3 deploy/backup/render_units.py --prefix "$PREFIJO" --code "$CODIGO" --work "$CHECKOUT" \
  --config "$CONFIG" --user "$USUARIO_COPIA" --app_user "$USUARIO_WEB" \
  --python /usr/bin/python3 --state "$ESTADO_NUEVO" "$UNIDADES_NUEVAS"
systemd-analyze verify "$UNIDADES_NUEVAS"/*.service "$UNIDADES_NUEVAS"/*.timer
```

La plantilla diaria usa 22:20, 22:23, 22:30 y 22:32 en America/Bogota. Primero se arman cierre y rescate. La apertura arma el temporizador interno de captura. No habilitar el disparo interno por separado. Para una transición puntual mantener los calendarios de apertura y captura desarmados y proporcionar al cierre y al rescate fechas absolutas únicas, futuras y verificadas, dentro de una hora. No solapar con el ciclo diario. El temporizador de cierre debe dejar margen para el rescate y las comprobaciones. Si no alcanza la ventana, no iniciar.

El directorio de configuración protegido contiene estos archivos separados. Usar valores aprobados y nunca copiar un entorno de pruebas.

| Archivo | Contenido esperado |
|---|---|
| window.env | BACKUP_WRITER_UNITS completo, WINDOW_HEALTH por HTTPS, WINDOW_SHA de 40 caracteres y WINDOW_RELEASE_LOCK compartido con el despliegue. Sin secretos |
| application.env | Mismo entorno protegido de la web. Incluir DATABASE_URL y flag de Libro. No duplicar credenciales en la guía |
| probe.env | WINDOW_DATABASE, WINDOW_LOGIN y WINDOW_PORT verificados de forma independiente. Sin URL |
| backup.env | BACKUP_ENVIRONMENT, BACKUP_PRIVATE_ROOT, BACKUP_GPG_FINGERPRINT, BACKUP_WRITER_UNITS idéntico al del coordinador, WINDOW_SHA, BACKUP_PG_SERVICE, BACKUP_PG_USER, BACKUP_PG_DBNAME, BACKUP_PG_HOST y BACKUP_PG_PORT |
| pg_service.conf | Única sección indicada por BACKUP_PG_SERVICE y solo user, dbname, host de socket absoluto y port. Ningún password ni comando |
| pgpass | Una sola línea de socket o localhost, puerto, base, lector y secreto. Archivo 0600, custodia de administración |
| recipient.asc | Clave pública aprobada para cifrado. Clave privada bajo custodia separada |

El gestor de unidades entrega las credenciales a un directorio transitorio. Se instalan como 0600 dentro de RuntimeDirectory 0700 porque libpq rechaza una entrada de grupo incluso cuando el acceso de systemd es por ACL. Al terminar la unidad se retiran esos archivos temporales. Mantener los archivos fuentes restringidos. Usar binarios del sistema y directorios no modificables por las identidades de servicio.

## Autenticación

Anteponer el bloque completo al HBA existente, antes de includes y reglas generales, sin alterar el resto. Solo se permite mantenimiento y lector por socket y ejecución por loopback IPv4 e IPv6, siempre con SCRAM. Se deniega el resto, incluida replicación física. El propietario se crea sin LOGIN. No cambiar las ACL de otras bases. Las reglas dependen de la primera coincidencia y una recarga no desconecta sesiones existentes. Revisar la [documentación de pg_hba.conf](https://www.postgresql.org/docs/16/auth-pg-hba-conf.html).

1. En una ventana aprobada conservar el HBA actual, sus metadatos, la sesión DBA y un acceso de recuperación independiente. Comprobar que los nombres están libres y no se utilizan por otro producto.
2. Revisar el diff de solo el prefijo. Sustituir atómicamente, revisar pg_hba_file_rules en orden, cero errores, recargar y comprobar pg_conf_load_time. No dejar credenciales nuevas válidas hasta que las reglas sean efectivas.
3. Crear los roles mediante la transición aprobada. Validar conexiones nuevas por cada transporte y a cada base, denegación de SET ROLE salvo mantenimiento al propietario y continuidad de los demás productos.
4. Ante un error previo al cambio de propiedad retirar el prefijo conservando el original y repetir recarga y comprobaciones. Si ya hay logins nuevos con clave, no retirar el prefijo mientras puedan autenticarse. Mantener el aislamiento y aplicar el retorno de conexión limitado. No suprimir barreras del resto del clúster.

## Ejecución futura, sujeta a nueva autorización

1. Confirmar 0041, huellas de tablas, SQL y versión. Fotografiar servicios, temporizadores, cola, importes, archivos y controles. Exigir inventario completo sin escritores desconocidos. Conservar Recaudos y avisos Bre-B, Libro apagado, piloto detenido y ausencia de movimientos o convenios nuevos por esta intervención.
2. Congelar despliegues y entradas. Armar cierre y rescate puntuales. Iniciar la unidad hold con systemctl start --no-block, esperar estado persistido y confirmar manualmente el drenaje, incluidos clientes ajenos y transacciones preparadas. No dar por hecho que un start asíncrono completó la pausa.
3. Obtener una copia coherente con el mecanismo anterior revisado antes de modificar la propiedad. Comprobar lateral y manifiesto y ensayar restauración aislada. Repetir el cotejo del corte inmóvil.
4. Aplicar la barrera HBA. Ejecutar transicion.sql como DBA con target, owner, legacy, maint, runtime y backup. Este SQL crea los roles y mueve propiedad dentro de una misma transacción, incluyendo matriz.sql y controles.sql. No adelantar el aprovisionamiento de claves.
5. Confirmar el resultado desde otra sesión. Provisionar secretos solo dentro de la ventana autorizada. Verificar ACL, servicio de copia, usuario de aplicación y mantenimiento. Ejecutar verificar.sql desde el nuevo login de ejecución. Mantener cerradas las entradas y los escritores.
6. Actualizar atómicamente la conexión compartida, la expectativa independiente de probe y las credenciales del lector. Probar probe y las conexiones en frío. Disparar la unidad capture explícitamente mientras hold permanece activo, sin depender del horario diario. Exigir un archivo nuevo, Result=success, journal de identidad, SHA-256, restauración independiente y cotejo de tablas, secuencias, cola y privados. No considerar un servicio omitido por una condición como captura.
7. Cotejar el estado drenado con el inicial drenado. Requerir cero sesiones ajenas al diagnóstico y trabajos en vuelo. Con comprobaciones satisfactorias solicitar resume explícito. Este paso verifica la conexión antes de reabrir. Restituye solo los servicios anteriormente activos, comprueba la salud y repone los temporizadores.
8. Confirmar identidades y servicios en marcha, saldos y huellas. Tras reconectar no comparar el número de clientes con el cero exigido durante el drenaje. Probar lectura de Admin, portal, Cartera, Recaudos y soportes con permisos vigentes antes de retirar el mantenimiento. No probar pagos ni correos reales.

## Cierre y recuperación

En ciclo automático, close y rescue actúan independientemente del proceso de apertura. Detienen el disparo y la captura, exigen proceso terminado, versión correcta y prueba de conexión satisfactoria. En hold ninguno concede permiso de reapertura. Una conexión incierta exige mantener cerradas las entradas y escalar. Un cierre fallido conserva la fotografía. Si se pierde el coordinador comprobar el bloqueo, la señal de ventana y el journal antes de proceder.

Antes de COMMIT confirmar si la transacción abortó y comprobar propiedad anterior. Un COMMIT ambiguo se resuelve por catálogo desde una sesión diferente. Después de confirmar, drenar y usar solo recuperar.sql con mode=fallback para el login anterior. Reponer su conexión y su expectativa de prueba, verificar que hereda derechos limitados sin DDL ni SET y volver a comprobar. Tras corregir la causa, drenar y retirar la concesión mediante mode=normal. Una denegación de DML requiere revisión de la matriz. No devolver propiedad, restaurar encima de la base ni utilizar el retorno para corregir diferencias de datos.

## Regresión local

En Linux, desde la raíz del repositorio, ejecutar `PYTHONPATH=deploy/postgresql python3 -B deploy/backup/test_controls.py -v`. Estas pruebas rápidas no sustituyen el ensayo real con systemd y PostgreSQL. Las unidades generadas se revisan y prueban en una instancia aislada. No se instalan desde el renderizador.
