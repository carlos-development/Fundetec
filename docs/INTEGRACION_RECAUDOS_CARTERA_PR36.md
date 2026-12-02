# Integración de Recaudos y Cartera sobre el PR #36

## Alcance del candidato

La base es el cambio de correo del PR #36, `da6e186443a4a1fa6e346016a84c3364756fcff7`. Se incorporan el reparto por destinatario del Tablero de Recaudos, el detalle de la cuota aplicada y la navegación de Cartera probados hasta `d3e51d3`. El despacho y la auditoría usan el código del PR #36. La configuración de copias por institución se conserva.

## Puntos de partida comprobados el 1 de diciembre de 2026

| Entorno | SHA | Migraciones educativas posteriores a 0038 |
| --- | --- | --- |
| Producción | `da6e186443a4a1fa6e346016a84c3364756fcff7` | `0039_copia_institucional_correcciones` |
| Staging | `5e33d6edfe92d14492631283a7e3a4bad6e5d66a` | `0039_convenio_recuperacion_programa`, `0040_correcciones_institucionales` |

Ambos entornos tenían su plan vacío con el release que servían. La migración 0040 de staging incluyó el indicador de copia institucional y las restricciones de correo que producción recibió por su propia 0039. Además añadió `indicaciones_por_cara` a la decisión documental.

## Plan por origen

Usar el candidato para consultar `python manage.py migrate --plan` contra la base de destino en lectura y cotejar todos los nombres de la columna correspondiente. El destino común es `financiacion_educativa.0041_unificar_recaudos_correos`.

| Origen | Operaciones en orden |
| --- | --- |
| Producción | `0039_convenio_recuperacion_programa` añade el indicador de recuperación a los convenios existentes con valor inicial falso. `0040_compat_indicaciones` añade el campo JSON de las decisiones con valor inicial vacío. `0041_unificar_recaudos_correos` reúne ambas ramas. |
| Staging | `0040_compat_copia_correcciones` comprueba el indicador institucional ya existente, conserva sus valores y reinstala las dos restricciones de consistencia del outbox dentro de la transacción. `0041_unificar_recaudos_correos` reúne ambas ramas. |

Los dos archivos 0039 y el 0040 original conservan su contenido histórico. Django reconoce los dos reemplazos unitarios mediante `replaces`. La operación de correo que el plan describe como `Add field copiar_correcciones_jowalth` reutiliza la columna existente de staging tras comprobar su procedencia, tipo y nulabilidad. La restricción única por original y tipo de copia permanece vigente. Los reemplazos y la unión son estructurales. Ninguno llama al despachador ni recupera correos.

La decisión educativa conserva el campo JSON de staging para poder leer y escribir decisiones sobre el esquema común. Este candidato contiene las pantallas de Recaudos y Cartera. La rama reproducible del ensayo apunta a d43eb678a6dd72401e7fb2fd525d78de04d4d729. El candidato completo de staging integra además la tarjeta de aprobadas del PR #34 y la captura de cámara, la edición de indicaciones por cara y la sustitución de documentos de 5e33d6ed. Estos cambios de aplicación usan el mismo plan de migraciones.

## Aplicación en una ventana posterior

1. Registrar el SHA y el historial completo de migraciones del destino. Verificar el checkout y el plan anterior. Guardar el conteo de convenios y una comparación de sus campos, la configuración de las instituciones y la cantidad y estado de las copias enlazadas. Usar identificadores y conteos en la evidencia operativa.
2. Coordinar la pausa de escritores y del outbox durante el cambio con el procedimiento del entorno. Registrar sus estados previos y obtener un respaldo PostgreSQL verificado antes de aplicar el esquema. En staging se vuelven a validar restricciones sobre el outbox y PostgreSQL necesita tomar bloqueo de la tabla. En producción deben reiniciarse los procesos que crean decisiones antes de reabrir escrituras. El nuevo campo JSON es obligatorio y su valor inicial lo proporciona Django.
3. Ejecutar `python manage.py migrate --noinput` con el candidato. Django administra los registros del historial. Ejecutar `python manage.py migrate --check`, `python manage.py check` y `python manage.py collectstatic --noinput`. Confirmar el destino 0041 y un segundo plan vacío.
4. Cotejar los controles de la base antes de reabrir escrituras. En producción los convenios previos mantienen su reparto y comienzan con la recuperación de capital desactivada. En staging deben conservarse todos los valores preexistentes, incluidas las indicaciones por cara. Confirmar la habilitación de Jowalth, la auditoría de Soporte y la unicidad por correo original. Restaurar los servicios a su estado registrado y verificar `/health/`, el tablero y el detalle de Cartera con los permisos de consulta vigentes.
5. Ante un fallo antes de reabrir escrituras, mantener la pausa y restaurar el SHA y la base del mismo punto de reversión según el procedimiento operativo. Si el servicio ya volvió a aceptar escrituras o a despachar correo, reconciliar esos eventos antes de restaurar una copia anterior. Un envío SMTP tiene efectos fuera de PostgreSQL.

El ensayo usa datos ficticios y el backend de correo en memoria. El expediente histórico ya procesado queda fuera de la preparación y de la comprobación del despliegue.

## Evidencia del ensayo aislado

Los releases desplegados usaban PostgreSQL 16.15. En PostgreSQL 16.13 se reconstruyó cada historial desde su propio SHA y se comparó la lista completa de migraciones con la consulta de solo lectura del entorno. Coincidieron los 149 registros de origen productivo y los 150 de staging.

En cada base se crearon dos convenios ficticios y dos correos originales, uno manual y uno automático, cada uno con su copia institucional y su auditoría ya procesadas. Se compararon todas las columnas y claves de los convenios, la configuración institucional, las decisiones y las seis filas previas de outbox. Se verificaron los valores iniciales de las columnas nuevas. El conjunto conservó las vigencias, porcentajes, aprobador, marcas de recuperación y fechas de envío.

Tras la actualización se generaron dos correcciones nuevas de Jowalth por origen. Cada original tuvo una sola copia a Dirección y una de auditoría a Soporte. Volver a invocar la recuperación reutilizó las filas y volver a procesar la cola mantuvo el número de mensajes. Dos correcciones de otra institución generaron únicamente sus respectivas copias de auditoría. El transporte fue en memoria.

Ambos historiales finales contienen las mismas 154 migraciones. Una segunda ejecución de `migrate` dejó el plan vacío. Los dos volcados completos del esquema coincidieron byte a byte al usar `pg_dump --schema-only --no-owner --no-privileges` y retirar el token aleatorio de sesión de pg_dump. SHA-256 de ambos archivos normalizados: `f8c81128e31f9a4d20bc0d45c2f9fe8d9a7857ca76da8b90d40fcba8034a54e4`.
