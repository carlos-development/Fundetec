from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('financiacion_educativa', '0044_integridad_recaudos')]
    operations = [
        migrations.AlterField(
            model_name='conveniorepartointereseducativo',
            name='vigente_hasta',
            field=models.DateField(blank=True, null=True),
        ),
    ]
