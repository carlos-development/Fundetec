# Respaldo lógico en línea · PostgreSQL 16 y almacenamiento local

El temporizador fundetec-online.timer dispara la captura a las 22:23 de Bogotá.
La unidad de copia nunca invoca a Nginx ni a los escritores. Requiere systemd
con OpenFile, almacenamiento POSIX local, ACL heredables, bloqueo de versiones
y un checkout con el SHA fijado por el procedimiento de release. Instalar la
regla de tmpfiles fundetec-online.conf para crear el bloqueo al arrancar.
Mantener separados la clave privada y el destino de publicación.

## Contrato

1. Usar el lector restringido y los módulos reader.py y fundetec_backup.py
   aprobados. Instalar online.py y online_catalog.py a su lado. Verificar las
   rutas de la unidad, la huella de la clave pública, permisos, espacio temporal
   y permanente. Revisar systemd-analyze verify y el calendario efectivo.
2. El lector recibe del gestor el descriptor de exclusión del release. Conserva
   flock durante la ejecución completa. Un despliegue debe detener el temporizador
   en línea y esperar a que su servicio termine antes de usar el procedimiento
   drenado. No cambiar el esquema ni el checkout fuera de este protocolo.
3. Cada alta escribe en un temporal del directorio privado, fuerza la escritura
   y publica el nombre sin reemplazo antes de guardar la referencia. Los nombres
   de Django son versionados. El reemplazo conserva el anterior. Toda eliminación
   física debe pasar por PrivateFileSystemStorage.delete después del commit o
   como limpieza de un alta fallida. No editar objetos en sitio.
4. El lector comparte el bloqueo del directorio con otros lectores desde antes
   del corte hasta abrir los archivos referenciados. Sólo la eliminación física
   necesita exclusión durante ese intervalo. Los descriptores mantienen las
   versiones aun tras unlink. No se copian huérfanos. Se rechazan enlaces,
   referencias sin huella o no locales, subdirectorios enlazados y tamaños
   inconsistentes. El límite de descriptores exige revisar capacidad antes de
   aproximarse a 16.384 objetos. Ampliar el catálogo antes de añadir FileFields.
5. Un único psql conserva REPEATABLE READ READ ONLY y el snapshot exportado
   hasta que pg_dump termine. El catálogo incluye referencias, todas las tablas,
   restricciones, disparadores, totales de banco, aplicaciones y libro por tipo,
   y migraciones. Los importes compensados se contrastan por separado. Las
   secuencias positivas se verifican contra las columnas propietarias antes y
   después de restaurar. Aceptar huecos, nunca una colisión o ciclo.
6. La unidad relee el tar, coteja el manifiesto interno y publica el directorio
   con el cifrado y el SHA-256 por rename en el mismo volumen. Si falla, consultar
   el journal de fundetec-online y fundetec-online-alert, verificar el último
   directorio válido y el espacio disponible. No considerar .pending-* como
   generaciones. No borrar generaciones anteriores automáticamente. La alerta
   es local. El hash adyacente no autentica frente a un VPS comprometido.

## Recuperación

En un equipo de recuperación sin servicios externos ni trabajadores, verificar
el SHA-256 frente a la evidencia custodiada y al archivo .sha256. Descifrar con
GPG en flujo hacia online_restore.extract(stream, destino_nuevo, sha_release).
Comprobar salida cero de GPG. Restaurar database.dump con pg_restore de la
misma versión mayor, --exit-on-error --no-owner --no-acl en una base nueva
sin oyente de red. Ejecutar online_catalog.verify_database(pg, metadata)
con el entorno libpq aislado y los metadatos devueltos por extract.
Si se rechaza alguna secuencia, investigar en aislamiento sin rebobinarla.
Restablecer permisos y ACL auditados antes de usar la raíz nueva. Verificar salud,
Centro, Cartera y la autorización de soportes con actores sintéticos en QA.
Revisar leases, avisos y firmas ambiguas antes de conectar proveedores.
No reactivar trabajadores contra una copia de prueba.

## Cambio de calendario y contingencia

Ensayar el servicio sin habilitar su calendario. Exigir dos restauraciones
productivas aisladas, cortes sintéticos concurrentes y pruebas de fallo.
En ausencia de ventana activa, retirar únicamente los temporizadores de
apertura, cierre y rescate diarios anteriores, mantener captura deshabilitada
como estaba y habilitar sólo el nuevo temporizador. Verificar el próximo disparo.
Si el cambio falla, detener el nuevo temporizador y restituir primero cierre y
rescate y luego apertura. No detener una copia ya activa ni retirar sus seguros.
Conservar las unidades y el procedimiento drenado para despliegues, migración,
contingencia y recuperación excepcional. Tras un release actualizar WINDOW_SHA,
revalidar el catálogo y la matriz, dejar el calendario en línea como único diario.
La ventana diaria anterior no debe reactivarse automáticamente al cerrar un release.
