from importlib import import_module

from django.db import migrations
from django.db.migrations.recorder import MigrationRecorder


APP = 'financiacion_educativa'
ORIGINAL = '0039_copia_institucional_correcciones'
STAGING = '0040_correcciones_institucionales'
original = import_module(f'{APP}.migrations.{ORIGINAL}').Migration


class AddCorrectionFlag(migrations.AddField):
    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        # Staging shipped the same flag in 0040. Keep every existing institution setting.
        connection = schema_editor.connection
        model = to_state.apps.get_model(app_label, self.model_name)
        with connection.cursor() as cursor:
            description = connection.introspection.get_table_description(cursor, model._meta.db_table)
        column = next((item for item in description if item.name == self.name), None)
        if column is None:
            return super().database_forwards(app_label, schema_editor, from_state, to_state)
        if ((APP, STAGING) not in MigrationRecorder(connection).applied_migrations() or column.null_ok or
                connection.introspection.get_field_type(column.type_code, column) != 'BooleanField'):
            raise RuntimeError('El campo institucional registrado por 0040 no coincide con el esquema esperado.')


class Migration(migrations.Migration):
    replaces = [(APP, ORIGINAL)]
    dependencies = original.dependencies
    # Rebuild the two outbox checks using the exact validated production definitions.
    operations = [
        AddCorrectionFlag(operation.model_name, operation.name, operation.field)
        if isinstance(operation, migrations.AddField) and operation.name == 'copiar_correcciones_jowalth'
        else operation
        for operation in original.operations
    ]
