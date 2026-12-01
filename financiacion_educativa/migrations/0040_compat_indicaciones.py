from django.db import migrations, models


class Migration(migrations.Migration):
    # The parallel mail branch owns the outbox checks and the institution flag.
    # The per-face JSON field is the only additional DDL in staging's original 0040.
    replaces = [('financiacion_educativa', '0040_correcciones_institucionales')]
    dependencies = [('financiacion_educativa', '0039_convenio_recuperacion_programa')]
    operations = [
        migrations.AddField(
            model_name='decisionrevisioneducativa',
            name='indicaciones_por_cara',
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
